"""Synthetic, in-memory owner alerts. No messaging or external services."""
from datetime import datetime, timezone
import os
import sqlite3
import unittest
import uuid

from scena_database import Connection
from scena_web import funnel, funnel_ledger, intake
from scena_web.funnel_alerts import alerts

START = datetime(2026, 12, 20, 12, tzinfo=timezone.utc).timestamp()
NOW = START + 3600


class AlertTests(unittest.TestCase):
    def setUp(self):
        if os.getenv('SCENA_DB_DRIVER') == 'libsql':
            import libsql
            self.db = Connection(libsql.connect(':memory:', isolation_level=None), remote=True)
        else:
            self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        for sql in intake.SCHEMA + funnel.SCHEMA + funnel_ledger.SCHEMA:
            self.db.execute(sql)

    def application(self, state, created=START, stored=None, size=0):
        key = str(uuid.uuid4())
        self.db.execute("""INSERT INTO intake
            (id,state,created,reserved_bytes,answers,fingerprint,manifest,ip_hash,expires)
            VALUES (?,?,?,?,'PII','PRIVATE','PHOTOS','IP_HASH',?)""",
            (key,state,created,size,NOW+86400))
        if stored is not None:
            funnel.record(self.db, (['not-for-email'] * len(funnel.NAMES.split(',')), [], None), key)
            self.db.execute('UPDATE intake_attribution SET stored=? WHERE intake_id=?', (stored,key))
        return key

    def poll(self):
        return alerts(self.db, START, NOW, 10000)

    def test_delivery(self):
        self.assertEqual(self.poll(), [])
        for state in ('sent', 'uploading'):
            self.application(state)
        self.application('failed', START-1)
        self.application('failed', NOW+1)
        self.application('sending', stored=NOW-599)
        self.application('sending', NOW-599)
        self.assertEqual(self.poll(), [])
        old = self.application('sending', START-10, NOW-600)
        first, = self.poll()
        self.assertIn(old[:8], first[2])
        self.assertIn('10 минут', first[2])
        for state in ('uncertain', 'failed'):
            self.db.execute('UPDATE intake SET state=? WHERE id=?', (state,old))
            next_alert, = self.poll()
            self.assertEqual(first[0], next_alert[0])
        self.db.execute("UPDATE intake SET state='sent' WHERE id=?", (old,))
        self.assertEqual(self.poll(), [])
        for state in ('failed', 'uncertain'):
            self.application(state, NOW)
        self.application('sending', NOW-600)
        self.assertEqual(len(set(a[0] for a in self.poll())), 3)
        for private in ('PII', 'IP_HASH','PHOTOS', 'PRIVATE', 'not-for-email', old):
            self.assertNotIn(private, str(first))

    def test_ledger(self):
        key = self.application('sent', START-86400)
        def record(op, created, **fields):
            funnel_ledger.post(self.db, dict(operation=op,confirmed=True,date='2026-12-19',**fields),created)
        def pay(ref, when):
            record('payment',when,payment_id=ref,intake_id=key,order_id='ORDER',customer_id='CUSTOMER',
                   lines=[dict(line_id='LINE',product_code='pro',months=1,
                               subscription_id='SUB'+ref,amount_minor=123456)])
        pay('OLD',START-1)
        pay('PAYMENT',START)
        pay('FUTURE',NOW+1)
        record('refund',START+1,refund_id='PAYMENT',payment_id='PAYMENT',line_id='LINE',amount_minor=7)
        record('cancel',NOW,subscription_id='SUBPAYMENT')
        rows = self.poll()
        self.assertEqual(rows,self.poll())
        self.assertEqual([k.split(':')[0] for k,_,_ in rows],['payment','refund','cancel'])
        self.assertIn('1 234,56 MDL',rows[0][2])
        self.assertIn('0,07 MDL',rows[1][2])
        self.assertIn('19.01.2027',rows[2][2])
        for private in (key,'CUSTOMER','ORDER','PAYMENT','SUBPAYMENT','LINE'):
            self.assertNotIn(private,str(rows))

    def test_thresholds(self):
        self.application('uploading', START-1, size=7999)
        self.assertFalse(self.poll())
        self.db.execute("""WITH RECURSIVE s(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM s WHERE i<1599)
            INSERT INTO intake(id,state,created,reserved_bytes,answers,fingerprint,manifest,ip_hash,expires)
            SELECT 'tmp-'||i,'uploading',0,CASE WHEN i=1 THEN 1 ELSE 0 END,'','','','',1 FROM s""")
        self.assertEqual([a[0] for a in self.poll()], ['capacity:reservations:80','capacity:photos:80'])
        self.db.execute("""INSERT INTO intake(id,state,created,reserved_bytes,answers,fingerprint,manifest,ip_hash,expires)
             SELECT 'extra-'||id,'uploading',0,5,'','','','',1 FROM intake LIMIT 300""")
        self.assertEqual([a[0] for a in self.poll()], ['capacity:reservations:95','capacity:photos:95'])
        self.assertEqual(len(self.poll()), 2)
