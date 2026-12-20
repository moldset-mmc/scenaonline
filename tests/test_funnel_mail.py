"""Exercise scheduling/delivery without leaving the process or sending mail."""
import asyncio
from datetime import datetime
from types import SimpleNamespace
import json
import os
import sqlite3
import unittest
from unittest.mock import AsyncMock,patch
from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application

from scena_database import Connection
from scena_web import funnel, funnel_ledger, intake, funnel_mail as mail

ENV={'VERCEL_ENV':'production','SCENA_WEB_TESTING':'0','SCENA_MAIL_DISABLED':'0',
     'SCENA_FUNNEL_DISABLED':'0','CRON_SECRET':'local-fixture-only','SCENA_REPORT_TO':'owner@example.invalid',
     'RESEND_FROM_EMAIL':'test@example.invalid','RESEND_API_KEY':'offline'}


def at(local):
    return datetime.fromisoformat(local).replace(tzinfo=mail.ZONE).timestamp()


class QueueTests(unittest.TestCase):
    def setUp(self):
        if os.getenv('SCENA_DB_DRIVER')=='libsql':
            import libsql
            db=Connection(libsql.connect(':memory:',isolation_level=None),remote=True)
        else:
            db=sqlite3.connect(':memory:',isolation_level=None)
        self.db=db
        self.addCleanup(db.close)
        db.row_factory=sqlite3.Row
        for sql in intake.SCHEMA+funnel.SCHEMA+funnel_ledger.SCHEMA:
            db.execute(sql)
        self.start=at('2026-12-20T21:50')
        mail.init(db,self.start)
        self.poll(self.start)

    def poll(self,now):
        mail.scan(self.db,now,256*1024*1024)

    def check(self,now):
        self.db.execute('UPDATE funnel_mail_clock SET heartbeat=?',(now,))
        return mail.state(self.db,now)

    def test_single_test_and_day(self):
        db=self.db
        self.assertFalse(self.check(self.start))
        item=mail.claim(db,self.start)
        self.assertEqual(item[0],mail.TEST)
        self.assertIn('SCENA-CHECK-',item[1]['subject'])
        self.assertNotIn('scheduled_at',item[1])
        self.assertIsNone(mail.claim(db,self.start+1))
        mail.finish(db,item,self.start+2,None)
        mail.init(db,self.start+3)
        self.poll(self.start+3)
        self.assertTrue(self.check(self.start+4))
        self.assertIsNone(mail.claim(db,self.start+4))
        tomorrow=at('2026-12-21T06:10')
        self.poll(tomorrow)
        item=mail.claim(db,tomorrow)
        self.assertEqual(item[0],'daily:2026-12-20')
        self.assertEqual(item[1]['scheduled_at'],'2026-12-21T06:30:00Z')
        self.assertIn('Instagram',item[1]['text'])
        mail.finish(db,item,tomorrow+1,None)
        self.poll(tomorrow+3600)
        self.assertTrue(self.check(tomorrow+10800))
        self.assertIsNone(mail.claim(db,tomorrow+10801))

    def test_offsets_and_first_activation(self):
        for d,hour in [('2026-12-21',6),('2027-03-28',5),('2027-10-31',6)]:
            due=at(d+'T08:30')
            self.assertEqual(datetime.fromtimestamp(due,mail.timezone.utc).hour,hour)
            times=list(mail.daily_times(due-15000,due-3600))
            self.assertEqual(times[0][1],due)
            self.assertEqual(list(mail.daily_times(due+1,due+60)),[])

    def test_retry_and_ambiguous_delivery(self):
        db=self.db
        t=self.start
        first=mail.claim(db,t)
        mail.finish(db,first,t+1,'transport')
        self.assertIsNone(mail.claim(db,t+10))
        retry=mail.claim(db,t+35)
        self.assertEqual(first[:2],retry[:2])
        mail.finish(db,first,t+36,None)
        self.assertFalse(self.check(t+37))
        self.assertIsNone(mail.claim(db,t+86400))
        self.assertFalse(self.check(t+86400))
        self.assertIsNone(mail.claim(db,t+86401))

    def test_delivery_urgent(self):
        t=self.start+10
        first=mail.claim(self.db,t)
        mail.finish(self.db,first,t+1,None)
        self.db.execute("""INSERT INTO intake(id,state,created,reserved_bytes,answers,fingerprint,manifest,ip_hash,expires)
            VALUES ('ref','failed',?,0,'private','private','private','private',?)""",(t,t+86400))
        self.poll(t+2)
        item=mail.claim(self.db,t+3)
        self.assertTrue(item[0].startswith('delivery:'))
        self.assertNotIn('private',str(item))
        mail.finish(self.db,item,t+4,None)
        self.poll(t+5)
        self.assertIsNone(mail.claim(self.db,t+6))


class HandlerTests(AsyncHTTPTestCase):
    def get_app(self):
        return Application([(r'/cron',mail.Daily),(r'/status',mail.Health)])

    def test_protected(self):
        with patch.dict(os.environ,ENV),patch.object(mail,'run_once',new_callable=AsyncMock,return_value=True) as run:
            self.assertEqual(self.fetch('/cron').code,401)
            run.assert_not_awaited()
            headers={'Authorization':'Bearer '+ENV['CRON_SECRET']}
            self.assertEqual(self.fetch('/cron',headers=headers).code,200)
            run.assert_awaited_once()
            with patch.dict(os.environ,{'VERCEL_ENV':'preview'}):
                self.assertEqual(self.fetch('/cron',headers=headers).code,401)
                self.assertFalse(json.loads(self.fetch('/status').body)['ready'])

    def test_outbound(self):
        with patch.dict(os.environ,ENV),patch.object(mail,'AsyncHTTPClient') as client:
            stub=AsyncMock(return_value=SimpleNamespace(code=200,body=b'{"id":"test"}'))
            client.return_value.fetch=stub
            body={'subject':'subject','text':'test'}
            for _ in range(2):
                self.assertIsNone(self.io_loop.run_sync(lambda:mail.deliver('ref',body)))
            a,b=(x.args[0] for x in stub.await_args_list)
            self.assertEqual(a.headers['Idempotency-Key'],b.headers['Idempotency-Key'])
            self.assertEqual(json.loads(a.body)['to'],[ENV['SCENA_REPORT_TO']])
            with patch.dict(os.environ,{'SCENA_WEB_TESTING':'1'}):
                self.assertEqual(self.io_loop.run_sync(lambda:mail.deliver('ref',body)),'disabled')
            self.assertEqual(stub.await_count,2)
