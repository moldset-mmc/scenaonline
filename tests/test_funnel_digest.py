"""Owner-only summaries use synthetic data on real temporary SQLite/libSQL."""
import unittest

from scena_web import funnel_digest as digest
from scena_web import funnel_ledger as ledger

if __package__:
    from . import test_funnel_report as fixtures
else:
    import test_funnel_report as fixtures


class DigestTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.ReportTests()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.db = self.f.db

    def summary(self, day='2026-10-01', at='2026-10-02T08:30'):
        return digest.build_digest(self.db,day,fixtures.stamp(at))

    def test_empty_no_money_and_no_incomplete_days(self):
        title, text = self.summary()
        self.assertIn('01.10.2026',title)
        self.assertIn('Визиты 0 · визитки 0 · заявки 0 · оплаты 0',text)
        self.assertIn('Поступления — (—)',text)
        self.assertIn('Внесённые расходы — (—)',text)
        self.assertNotIn('0,00 MDL',text)
        self.assertIn('Нет зафиксированных входов',text)
        for key in ('RU', 'RO', 'EN', 'Instagram', 'TikTok', 'YouTube'):
            self.assertIn(key,text)
        with self.assertRaises(ValueError):
            self.summary(day='2026-10-02')

    def test_replay_opt_out_drafts_delivery_and_privacy(self):
        v = self.f.visit(source='tiktok',locale='ro',campaign='private_tag')
        v['first']['content']='ro_a01'
        i = self.f.store(v,state='uncertain')
        self.f.store(None,state='uploading')
        other = self.f.store(None)
        self.db.execute('UPDATE intake SET message_id=33 WHERE id=?',(other,))
        self.f.pay(i,customer='private_client',pid='private_payment')
        self.f.pay(i,customer='private_client',pid='private_payment')
        self.f.expense(source='tiktok',campaign='private_tag')
        title, text = self.summary()
        self.assertIn('заявки 2 · оплаты 1',title)
        self.assertIn('Визиты 1 · визитки 1 · заявки 2 · оплаты 1',text)
        self.assertIn('доставлено 1 из 2. Без подтверждения — 1',text)
        self.assertIn('Заявки без аналитики 1 (0)',text)
        self.assertIn('Весь путь до оплаты прошли 1 из 1 (100,0%)',text)
        self.assertIn('TikTok · ro_a01 · 1 → 1 → 1 · 5,00 MDL',text)
        self.assertIn('RO · 1 → 1 → 1 · 5,00 MDL',text)
        self.assertIn('расходы 2,50 MDL',text)
        for private in (i, other, v['visitor_id'], v['card_id'], 'private', 'PRIVATE ANSWER'):
            self.assertNotIn(private,title + text)
        self.assertEqual(self.summary(),(title,text))

    def test_cash_on_payment_day_and_refunds_follow_original_source(self):
        v = self.f.visit(source='youtube',locale='en')
        v['first']['content']='untrusted_person'
        i = self.f.store(v)
        self.f.pay(i,lines=[dict(line_id='one',product_code='site',amount_minor=140000)])
        ledger.post(self.db,dict(operation='refund',confirmed=True,refund_id='r1',payment_id='one',
                    line_id='one',amount_minor=5099,date='2026-10-02'),fixtures.START+fixtures.DAY)
        title, text = self.summary(day='2026-10-02',at='2026-10-03T08:30')
        self.assertIn('заявки 0 · оплаты 0',title)
        self.assertIn('Визиты с согласием 0 (1)',text)
        self.assertIn('После возвратов −50,99 (1 400,00) MDL',text)
        self.assertIn('YouTube · 0 → 0 → 0 · −50,99 MDL',text)
        self.assertNotIn('untrusted_person',text)

    def test_autumn_day_has_25_hours(self):
        for stamp in ('2026-10-24T23:58','2026-10-25T00:10','2026-10-25T23:58','2026-10-26T00:08'):
            at=fixtures.stamp(stamp)
            self.f.store(self.f.visit(at=at),at=at+10)
        _, text = self.summary(day='2026-10-25',at='2026-10-26T08:30')
        self.assertIn('Визиты с согласием 2 (1)',text)
        self.assertIn('Заявки 2 (1)',text)

    def test_closed_group_and_later_payment(self):
        i=self.f.store(self.f.visit())
        self.f.expense()
        self.f.pay(i,at=fixtures.START+fixtures.DAY)
        _, text=self.summary()
        self.assertIn('заявки 1 · оплаты 0',text)
        self.assertNotIn('Стоимость привлечения (CAC) — 2,50',text)
        _, text=self.summary(day='2026-10-31',at='2026-11-01T08:30')
        self.assertIn('Первый вход 01.10.2026 · новых плательщиков за 30 суток — 1',text)
        self.assertIn('Стоимость привлечения (CAC) — 2,50 MDL',text)
