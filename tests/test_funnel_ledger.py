"""Only local synthetic transactions. No network, vendor credentials, or payment rails."""
from datetime import datetime, timezone
import os
import sqlite3
import unittest

from scena_database import Connection
from scena_web.funnel_ledger import SCHEMA, post, mrr


def utc(stamp):
    return datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc).timestamp()


INTAKE = 'acec562b-25e3-4fd4-b53d-5931225053bb'
LINE = dict(line_id='one', product_code='site', amount_minor=14567)
PRO = dict(line_id='two', product_code='pro', amount_minor=18000, months=3, subscription_id='plan-3')
DAY = '2026-01-31'
PAY = dict(operation='payment', payment_id='p1', customer_id='c1',
           order_id='o1', intake_id=INTAKE, lines=[LINE, PRO], date=DAY, confirmed=True)
REFUND = dict(operation='refund', refund_id='r1', payment_id='p1', line_id='two',
              amount_minor=3000, date='2026-02-10', confirmed=True)
CANCEL = dict(operation='cancel', date='2026-02-18', subscription_id='plan-3', confirmed=True)


class OwnerLedgerTests(unittest.TestCase):
    def setUp(self):
        if os.environ.get('SCENA_DB_DRIVER') == 'libsql':
            import libsql
            self.db = Connection(libsql.connect(':memory:', isolation_level=None), remote=True)
        else:
            self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('CREATE TABLE intake(id TEXT PRIMARY KEY,created REAL,state TEXT)')
        self.db.execute('INSERT INTO intake VALUES (?,?,?)', (INTAKE,utc('2026-01-30T22:10'),'failed'))
        for sql in SCHEMA:
            self.db.execute(sql)
        self.time = utc('2026-06-02T12:00')

    def record(self, body, **changes):
        self.db.execute('BEGIN IMMEDIATE')
        self.time += 1
        try:
            result = post(self.db, {**body, **changes}, self.time)
        except Exception:
            self.db.execute('ROLLBACK')
            raise
        self.db.execute('COMMIT')
        return result

    def test_payment_repeat_and_duplicates(self):
        p = self.record(PAY, amount_minor=32567)
        self.assertFalse(p['is_repeat'])
        self.assertFalse(p['duplicate'])
        self.assertEqual(p['periods'][0]['name'], 'subscription_started')
        self.assertTrue(self.record(PAY, lines=[PRO, LINE])['duplicate'])
        self.assertRaises(ValueError, self.record, PAY, lines=[LINE])
        self.assertRaises(ValueError, self.record, PAY, payment_id='p2', customer_id='someone_else')
        self.assertTrue(self.record(PAY, payment_id='p2', lines=[LINE])['is_repeat'])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM funnel_payments').fetchone()[0], 2)

    def test_missing_request_consent_date_and_field_guards(self):
        invalid = [dict(confirmed=False), dict(confirmed=1), dict(currency='EUR'), dict(date='2026-01-30'),
                   dict(date='2026-06-04'), dict(intake_id='00000000-0000-0000-0000-000000000000'),
                   dict(customer_id='qa@example.invalid'), dict(customer_id='tel_069123456'),
                   dict(order_id='+12345678'), dict(customer_id='069-12-34-56'), dict(note='private'), dict(amount_minor=14567), dict(lines=[]),
                   dict(lines=[LINE, LINE]), dict(lines=[PRO, dict(PRO, line_id='clone')])]
        for changes in invalid:
            with self.subTest(changes=changes):
                self.assertRaises(ValueError, self.record, PAY, **changes)
        for changes in (dict(amount_minor=0), dict(amount_minor=True), dict(amount_minor=1.1),
                        dict(months=1), dict(product_code='pro'), dict(product_code='unlisted'),
                        dict(quantity=-1), dict(discount_minor=-1)):
            self.assertRaises(ValueError, self.record, PAY, lines=[dict(LINE, **changes)])
        self.db.execute("UPDATE intake SET state='uploading'")
        self.assertRaises(ValueError, self.record, PAY)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM funnel_payments').fetchone()[0], 0)

    def test_refund_by_line_and_historical_mrr(self):
        self.record(PAY)
        self.assertRaises(ValueError, self.record, REFUND, date='2026-01-30')
        self.assertRaises(ValueError, self.record, REFUND, line_id='missing')
        self.assertFalse(self.record(REFUND)['duplicate'])
        self.assertTrue(self.record(REFUND)['duplicate'])
        self.assertRaises(ValueError, self.record, REFUND, amount_minor=2000)
        self.assertRaises(ValueError, self.record, REFUND, refund_id='r2', amount_minor=15001)
        self.record(REFUND, refund_id='r2', amount_minor=15000, date='2026-02-20')
        self.assertEqual(mrr(self.db, '2026-02-09')['pro'], 6000)
        self.assertEqual(mrr(self.db, '2026-02-10')['pro'], 5000)
        self.assertEqual(mrr(self.db, '2026-02-20')['subscriptions'], 0)
        self.assertTrue(self.record(PAY, payment_id='after', date='2026-03-01', lines=[LINE])['is_repeat'])

    def test_month_end_advance_payment_and_cancel(self):
        self.record(PAY)
        self.assertEqual(mrr(self.db, '2026-01-30')['subscriptions'], 0)
        self.assertEqual(mrr(self.db, '2026-04-29')['pro'], 6000)
        self.assertEqual(mrr(self.db, '2026-04-30')['pro'], 0)
        renewal = self.record(PAY, payment_id='p2', date='2026-02-12',
                              lines=[dict(PRO, months=1, amount_minor=7000)])
        self.assertEqual(renewal['periods'][0]['name'], 'subscription_renewed')
        self.assertFalse(self.record(CANCEL)['duplicate'])
        self.assertTrue(self.record(CANCEL)['duplicate'])
        self.assertRaises(ValueError, self.record, PAY, payment_id='p3', date='2026-03-01')
        self.assertEqual(mrr(self.db, '2026-04-29')['pro'], 6000)
        self.assertEqual(mrr(self.db, '2026-04-30')['pro'], 7000)
        self.assertEqual(mrr(self.db, '2026-05-30')['pro'], 0)

    def test_one_off_content_and_paid_retainer(self):
        self.record(PAY, lines=[dict(LINE, product_code='content'), dict(PRO, product_code='content')])
        self.assertEqual(mrr(self.db, DAY), {'pro':0, 'content':6000, 'subscriptions':1})
        self.assertRaises(ValueError, self.record, PAY, payment_id='wrong_product')
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM funnel_payments').fetchone()[0], 1)

    def test_day_expenses_replace_instead_of_accumulating(self):
        for network in ('instagram','youtube','tiktok'):
            cost = dict(operation='expense', source=network, campaign='video_a', date=DAY,
                        media=120, creative=45, sales=0, confirmed=True)
            self.assertFalse(self.record(cost)['duplicate'])
            self.assertTrue(self.record(cost)['duplicate'])
            self.assertFalse(self.record(cost, media=150)['duplicate'])
            self.assertRaises(ValueError, self.record, cost, media=-1)
            self.assertRaises(ValueError, self.record, cost, campaign='scena_qa_x')
        self.assertEqual(self.db.execute('SELECT SUM(media) FROM funnel_expenses').fetchone()[0], 450)
