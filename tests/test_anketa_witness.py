"""Contract regressions from the SCENA.LIFE audit. M numbers identify the original controls."""

import hashlib
import json
import re
from io import BytesIO
from unittest.mock import Mock

from PIL import Image
from tornado.testing import AsyncHTTPTestCase

from scena_web.domain_redirect import with_legacy_redirects

if __package__:
    from . import test_intake
else:
    import test_intake

payload, picture = test_intake.payload, test_intake.picture


class AnketaWitnessTests(AsyncHTTPTestCase):
    get_httpserver_options = test_intake.IntakeTests.get_httpserver_options
    request = test_intake.IntakeTests.request
    start = test_intake.IntakeTests.start

    def get_app(self):
        return with_legacy_redirects(test_intake.IntakeTests.get_app(self))

    def page(self, path):
        return self.fetch(path, headers={'Host': 'scena.life'}, follow_redirects=False)

    def stored_fields(self, **fields):
        data = payload()
        data['answers'].update(fields)
        self.start(data)
        return json.loads(self.store.row(data['id'])['answers'])

    def note(self, **fields):
        data = payload()
        data['answers'].update(fields)
        token = self.start(data)
        response = self.request(f'/api/intake/{data["id"]}/send', token=token)
        self.assertEqual(response.code, 200)
        self.assertEqual(self.telegram.calls, 1)
        return self.telegram.text

    def jpeg(self):
        content, meta = picture()
        data = payload([meta])
        token = self.start(data)
        base = f'/api/intake/{data["id"]}'

        def put():
            response = self.request(base + '/photos/0', content, token, 'PUT', mime='image/jpeg')
            self.assertEqual(response.code, 200)
            return json.loads(response.body)

        return data['id'], base, put

    def test_M05_retain_blank_campaign_value(self):
        """При переходе на /ru/ параметр utm_source с пустым значением сохраняется."""
        result = self.page('/?lang=ru&utm_source=&utm_content=qa')
        self.assertEqual(result.code, 308)
        self.assertEqual(result.headers['Location'], '/ru/?utm_source=&utm_content=qa')

    def test_M06_localized_page_titles(self):
        """Заголовок HTML обеих главных соответствует выбранному языку."""
        for path, title in [('/', 'fiecare are scena sa'), ('/ru/', 'у каждого своя сцена')]:
            response = self.page(path)
            self.assertEqual(response.code, 200)
            match = re.search('<title>([^<]+)</title>', response.body.decode())
            self.assertIsNotNone(match)
            self.assertEqual(match[1], 'SCENA.LIFE — ' + title)

    def test_M07_localized_open_graph(self):
        """Обе главные указывают правильный og:locale для предпросмотра ссылки."""
        for path, locale in [('/', 'ro_MD'), ('/ru/', 'ru_MD')]:
            response = self.page(path)
            self.assertEqual(response.code, 200)
            match = re.search('<meta property="og:locale" content="([^"]+)">', response.body.decode())
            self.assertIsNotNone(match)
            self.assertEqual(match[1], locale)

    def test_M08_romanian_diacritics(self):
        """Румынская анкета с диакритикой и языком Română принимается и сохраняется."""
        fields = self.stored_fields(name='Ștefania Țurcan', city='Chișinău', languages=['Română'])
        self.assertEqual(fields['name'], 'Ștefania Țurcan')
        self.assertEqual(fields['city'], 'Chișinău')
        self.assertEqual(fields['languages'], ['Română'])

    def test_M10_qr_feature(self):
        """Анкета с функцией «Визитка и QR» принимается и сохраняется."""
        fields = self.stored_fields(features=['Визитка и QR'])
        self.assertEqual(fields['features'], ['Визитка и QR'])

    def test_M11_two_character_name(self):
        """Имя из двух букв принимается без изменений."""
        self.assertEqual(self.stored_fields(name='Ян')['name'], 'Ян')

    def test_M12_maximum_name(self):
        """Имя ровно из 70 символов принимается без усечения."""
        name = 'А' * 70
        self.assertEqual(self.stored_fields(name=name)['name'], name)

    def test_M13_trim_name(self):
        """Пробелы по обоим краям имени удаляются перед сохранением."""
        self.assertEqual(self.stored_fields(name='  До́ра  ')['name'], 'До́ра')

    def test_M16_telegram_minimum(self):
        """Корректный Telegram-контакт из пяти символов после @ принимается."""
        self.assertEqual(self.stored_fields(contact='@abcde')['contact'], '@abcde')

    def test_M17_png_upload(self):
        """PNG принимается при регистрации заявки и при загрузке."""
        buf = BytesIO()
        Image.new('RGB', (20, 20), (150, 180, 150)).save(buf, format='PNG')
        raw = buf.getvalue()
        meta = {'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw), 'type': 'image/png'}
        data = payload([meta])
        token = self.start(data)
        response = self.request(f'/api/intake/{data["id"]}/photos/0', raw, token, 'PUT', mime='image/png')
        self.assertEqual(response.code, 200)
        self.assertEqual(json.loads(response.body), {'uploaded': True})

    def test_M21_ready_provider(self):
        """При готовности подменённого сервиса API возвращает ready=true."""
        response = self.fetch('/api/intake/status')
        self.assertEqual(response.code, 200)
        self.assertIs(json.loads(response.body)['ready'], True)

    def test_M24_hourly_limit_expires(self):
        """Через 61 минуту после четырёх заявок приём возобновляется."""
        for _ in range(4):
            self.start(payload())
        blocked = self.request('/api/intake/start', payload())
        self.assertEqual(blocked.code, 429)
        self.store.run(lambda db: db.execute('UPDATE intake SET created=created-3660'))
        self.start(payload())

    def test_M25_record_lifetime(self):
        """Срок действия, записанный в SQLite, составляет ровно 30 суток."""
        data = payload()
        self.start(data)
        row = self.store.row(data['id'])
        self.assertAlmostEqual(row['expires'] - row['created'], 30 * 86400, places=4)

    def test_M27_new_receipt(self):
        """Новая заявка до обработки имеет stored=false и delivered=false."""
        response = self.request('/api/intake/start', payload())
        self.assertEqual(response.code, 200)
        result = json.loads(response.body)
        self.assertIs(result['stored'], False)
        self.assertIs(result['delivered'], False)

    def test_M28_failed_delivery(self):
        """При явном отказе поставщика API не подтверждает доставку."""
        data = payload()
        token = self.start(data)
        self.telegram.result = ('failed', None)
        response = self.request(f'/api/intake/{data["id"]}/send', token=token)
        self.assertEqual(response.code, 200)
        self.assertEqual(json.loads(response.body), {'stored': True, 'delivered': False})
        self.assertEqual(self.store.row(data['id'])['state'], 'failed')

    def test_M30_jpeg_receipt(self):
        """Успешная загрузка JPEG возвращает uploaded=true."""
        _, _, put = self.jpeg()
        self.assertIs(put()['uploaded'], True)

    def test_M31_gallery_count(self):
        """После загрузки одной фотографии галерея возвращает count=1."""
        identifier, base, put = self.jpeg()
        put()
        token = self.store.token('gallery', self.store.row(identifier))
        response = self.request(base + '/gallery', token=token, method='GET')
        self.assertEqual(response.code, 200)
        self.assertEqual(json.loads(response.body), {'id': identifier, 'count': 1})

    def test_M32_idempotent_upload(self):
        """Два последовательных PUT одного файла приводят к одной операции записи."""
        self.store.write_blob = Mock(wraps=self.store.write_blob)
        _, _, put = self.jpeg()
        put()
        put()
        self.assertEqual(self.store.write_blob.call_count, 1)

    def test_M34_no_repeat_after_failure(self):
        """Повтор /send после явного отказа не дублирует вызов поставщика."""
        data = payload()
        token = self.start(data)
        self.telegram.result = ('failed', None)
        for _ in range(2):
            response = self.request(f'/api/intake/{data["id"]}/send', token=token)
            self.assertEqual(response.code, 200)
            self.assertEqual(json.loads(response.body), {'stored': True, 'delivered': False})
        self.assertEqual(self.telegram.calls, 1)

    def test_M36_romanian_notification(self):
        """В уведомлении о румынской заявке сохраняется выбор Română."""
        self.assertIn('Языки: Română', self.note(languages=['Română']))

    def test_M37_all_features_in_notification(self):
        """Обе выбранные функции попадают в уведомление."""
        note = self.note(features=['Визитка и QR', 'Запись на услуги'])
        self.assertIn('Нужно: Визитка и QR, Запись на услуги', note)
