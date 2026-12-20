"""HTTP regressions for full card data and honest short-form notifications."""
import json

from tornado.testing import AsyncHTTPTestCase

from scena_web.platform import document

if __package__:
    from . import test_intake
else:
    import test_intake


def link(href, kind='Website', label=''):
    return {'type': kind, 'label': label, 'href': href}


def card(contacts, language='Română'):
    data = test_intake.payload()
    data['answers'] = {
        'name': 'Test Ana', 'specialty': 'Другое', 'city': 'Bălți',
        'features': ['Визитка и QR'], 'languages': [language],
        'style': 'Доверюсь вам', 'about': '', 'notes': '', 'consent': True,
        'contact': 'ana@example.invalid', 'cardContacts': contacts,
    }
    return data


class CardContactsTests(AsyncHTTPTestCase):
    get_app = test_intake.IntakeTests.get_app
    get_httpserver_options = test_intake.IntakeTests.get_httpserver_options
    request = test_intake.IntakeTests.request
    start = test_intake.IntakeTests.start
    assert_error = test_intake.IntakeTests.assert_error

    def deliver(self, data):
        token = self.start(data)
        response = self.request(f"/api/intake/{data['id']}/send", token=token)
        self.assertEqual(response.code, 200)
        self.assertTrue(json.loads(response.body)['delivered'])
        self.assertEqual(json.loads(self.store.row(data['id'])['answers']), data['answers'])
        return self.telegram.text

    def test_full_contact_list_precedes_retry_identity_in_both_bundles(self):
        for language in ('ru', 'ro'):
            page = document(language, home=True).decode()
            self.assertNotIn('scenaRequestSummary(', page)
            self.assertIn('sceneRequestIdentity(t,sceneCardAnswers(e,L.data),we,l,submitVersion)', page)
            self.assertIn('const cardContacts = scenaValidContacts(draft)', page)

    def test_long_url_is_delivered_and_changes_fingerprint(self):
        url = 'https://example.org/book/' + 'a' * 140
        changed = 'https://example.org/book/' + 'b' * 140
        for language in ('Русский', 'Română'):
            data = card([link(url)], language)
            text = self.deliver(data)
            self.assertIn(url, text)
            self.assertIn(language, text)
            self.assertNotIn('Создадим вместе', text)
            self.assertNotIn('Без спешки', text)
            self.assertNotIn('Обсудим вместе', text)
            self.assertIn('не уточняли', text)
            self.assertEqual(self.deliver(data), text)
            data['answers']['cardContacts'][0]['href'] = changed
            self.assert_error(self.request('/api/intake/start', data), 409, 'conflict')
            self.assertIn(changed, self.deliver(card([link(changed)], language)))
        self.assertEqual(self.telegram.calls, 4)

    def test_each_contact_type_keeps_full_destinations_in_order(self):
        links = [
            link('https://www.instagram.com/ana/', 'Instagram'),
            link('https://t.me/example', 'Telegram'),
            link('https://wa.me/37360000000', 'WhatsApp'),
            link('https://example.org/', 'Website', 'Înscriere'),
            link('https://example.org/contact', 'Link'),
            link('tel:+37360000000', 'Телефон'),
            link('mailto:ana%40example.org', 'Email'),
        ]
        text = self.deliver(card(links))
        positions = [text.index(entry['href']) for entry in links]
        self.assertEqual(positions, sorted(positions))
        self.assertIn('Înscriere', text)

    def test_overflow_keeps_eight_entries_private_and_explicitly_marks_omissions(self):
        links = [link(f'https://example.org/{i}/'.ljust(512, str(i)), label='🎨' * 12) for i in range(8)]
        data = card(links)
        text = self.deliver(data)
        self.assertLessEqual(len(text.encode('utf-16-le')) // 2, 4096)
        count = sum(item['href'] in text for item in links)
        self.assertGreaterEqual(count, 6)
        self.assertLess(count, 8)
        self.assertIn(f'Не поместилось контактов: {8-count}', text)
        self.assertIn(data['id'], text)
        self.assertIn(links[0]['href'], text)
        self.assertEqual(text.count('https://example.org/'), count)
        row = self.store.row(data['id'])
        response = self.request(f"/api/intake/{data['id']}/gallery", method='GET',
                                token=self.store.token('gallery', row))
        self.assertEqual(json.loads(response.body), {'id': data['id'], 'count': 0})

    def test_malformed_contact_lists_never_reserve_storage(self):
        short = link('https://example.org/')
        for contacts in (None, 'url', [short] * 9, [None], [dict(short, id='extra')],
                         [link('https://example.org/'.ljust(513, 'a'))], [link(None)],
                         [link('https://example.org/', label='A' * 25)],
                         [link('https://example.org/', label='A\nB')],
                         [link('https://example.org/', 'Unknown')],
                         [link('https://user@example.org/')],
                         [link('https://example.org:90000/')],
                         [link('http://example.org/')],
                         [link('https://example.org/user', 'Instagram')],
                         [link('tel:12', 'Телефон')],
                         [link('mailto:a%40example.org%0A', 'Email')]):
            with self.subTest(contacts=contacts):
                data = card(contacts)
                self.assert_error(self.request('/api/intake/start', data), 400, 'invalid_form')
                self.assertIsNone(self.store.row(data['id']))

    def test_empty_list_and_legacy_schema_are_distinct(self):
        mixed = card([])
        mixed['answers']['timing'] = 'Без спешки'
        self.assert_error(self.request('/api/intake/start', mixed), 400, 'invalid_form')
        self.assertNotIn('Без спешки', self.deliver(card([])))
        self.assertIn('Сроки: Без спешки', self.deliver(test_intake.payload()))
