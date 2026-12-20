"""Local contract tests for the private report. All records are synthetic."""
from datetime import datetime
import json
import os
import sqlite3
import unittest
import uuid

from scena_database import Connection
from scena_web import funnel, funnel_ledger as ledger, funnel_report as report
from scena_web.intake import SCHEMA


def stamp(s):
    return datetime.fromisoformat(s).replace(tzinfo=report.ZONE).timestamp()


def key():
    return str(uuid.uuid4())


START = stamp('2026-10-01T12:00')
NOW = stamp('2026-12-20T10:00')
DAY = 86400
NORMAL = ['landing_view', 'example_view', 'card_started', 'card_created',
          'result_viewed', 'offer_viewed', 'offer_selected']


class ReportTests(unittest.TestCase):
    def setUp(self):
        if os.getenv('SCENA_DB_DRIVER') == 'libsql':
            import libsql
            self.db = Connection(libsql.connect(':memory:', isolation_level=None), remote=True)
        else:
            self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        for sql in SCHEMA + funnel.SCHEMA + ledger.SCHEMA:
            self.db.execute(sql)

    def visit(self, source='instagram', locale='ru', seq=None, *, at=START, last=None,
              route='home', visitor=None, card=None, campaign='promo'):
        events = []
        for n,name in enumerate(seq or NORMAL):
            e = {'name': name, 'at': int((at + n)*1000), 'id': key()}
            if name.startswith('example_'):
                e['example_id'] = 'mb_studio'
            if name.startswith('offer_'):
                e['product'] = 'site'
            events.append(e)
        return dict(visitor_id=visitor or key(), session_id=key(), card_id=card or key(),
                    locale=locale, route=route, consent=True, events=events, product='site',
                    first=dict(source=source,campaign=campaign), last=dict(source=last or source))

    def store(self, visit, at=START+10, *, state='sent', intake_id=None):
        intake = intake_id or key()
        self.db.execute("""INSERT INTO intake(id,created,state,answers,fingerprint,manifest,ip_hash,expires,reserved_bytes)
                        VALUES(?,?,?,'PRIVATE ANSWER','fp','files','hashed',?,0)""",(intake,at,state,at+30*DAY))
        if visit:
            data = funnel.decode(visit,at,start=True,sandbox=True)
            funnel.record(self.db,data,intake)
            if state != 'uploading':
                self.db.execute('UPDATE intake_attribution SET stored=?,delivered=? WHERE intake_id=?',
                                (at, at+1 if state=='sent' else None, intake))
        return intake

    def pay(self, intake, at=START+60, *, customer='client', pid='one', day=None, lines=None):
        return ledger.post(self.db,dict(operation='payment',confirmed=True,date=day or report._day(at),
                    intake_id=intake,customer_id=customer,payment_id=pid,order_id='order_'+pid,
                    lines=lines or [dict(line_id='a',amount_minor=500,product_code='site')]),at)

    def report(self, start='2026-10-01', end='2026-10-31', now=NOW):
        r = report.build(self.db,start,end,now)
        self.assertNotIn('PRIVATE ANSWER', json.dumps(r))
        return r

    def expense(self, source='instagram', campaign='promo', amount=200):
        ledger.post(self.db,dict(operation='expense',confirmed=True,date='2026-10-01',
                    source=source,campaign=campaign,media=amount,creative=40,sales=10),START+60)

    def test_matrix_nine_paths_and_replay(self):
        for s in ['instagram','tiktok','youtube']:
            self.expense(s)
            for loc in ['ru','ro','en']:
                v = self.visit(s,loc)
                intake = self.store(v)
                funnel.record(self.db,funnel.decode(v,START+10,start=True,sandbox=True))
                self.pay(intake,pid=s+loc,customer=s+loc)
        r = self.report()
        self.assertEqual(len(r['matrix']),9)
        for row in r['matrix']:
            for k in ('visitors','examples','starts','cards','results','offers','leads','delivered','payers'):
                self.assertEqual(row[k],1)
            self.assertIsNone(row['registered'])
        self.assertEqual(r['totals']['net'],4500)
        self.assertEqual(r['totals']['cac'],83)
        self.assertTrue(r['closed'])
        r = self.report(now=START+DAY)
        self.assertFalse(r['closed'])
        self.assertIsNone(r['totals']['cac'])

    def test_distinct_creatives_without_allocating_spend(self):
        for version in ('ru_a01','ru_b01'):
            v=self.visit()
            v['first'].update(medium='paid_social',content=version)
            key=self.store(v)
            if version=='ru_b01':
                self.pay(key)
        self.expense()
        a,b=self.report()['creatives']
        self.assertEqual((a['content'],a['net'],b['content'],b['net']),('ru_a01',None,'ru_b01',500))
        self.assertEqual((b['medium'],b['payers'],b['cac']),('paid_social',1,None))

    def test_no_fake_facts_or_income_without_ledger(self):
        r = self.report()
        self.assertIsNone(r['funnel']['visitors'])
        self.assertIsNone(r['totals']['net'])
        self.assertIsNone(r['totals']['pro_mrr'])
        self.store(self.visit(),state='uploading')
        self.store(self.visit(),state='uncertain')
        self.store(None)
        r = self.report()
        self.assertEqual(r['funnel']['visitors'],2)
        self.assertEqual(r['funnel']['leads'],1)
        self.assertEqual(r['funnel']['delivered'],0)
        self.assertEqual(r['funnel']['payers'],0)
        self.assertEqual(r['totals']['unattributed'],1)
        self.assertIsNone(r['totals']['net'])
        self.assertEqual(len(r['intakes']),2)

    def test_no_double_count_manual_refund_or_subscription(self):
        intake = self.store(self.visit(last='youtube'),state='failed')
        items = [dict(line_id='a',amount_minor=500,product_code='site'),
                 dict(line_id='p',amount_minor=2000,product_code='pro',subscription_id='sub',months=2)]
        self.pay(intake,lines=items)
        self.pay(intake,lines=items)
        self.pay(intake,pid='two',lines=items[1:],at=START+3*DAY)
        ledger.post(self.db,dict(operation='refund',confirmed=True,refund_id='ret',payment_id='one',
                    line_id='a',amount_minor=300,date='2026-10-02'),START+2*DAY)
        r = self.report()
        t = r['totals']
        self.assertEqual((t['net'],t['gross'],t['refunds'],t['new_payers'],t['repeat_payments']),
                         (4200,4500,300,1,1))
        self.assertIsNone(t['cac'])
        self.assertEqual((t['subscriptions'],t['renewals'],t['pro_mrr']), (1,1,1000))
        self.assertEqual(r['funnel']['payers'],1)
        self.assertEqual(r['funnel']['delivered'],0)
        self.assertEqual(r['sources'][0]['source'],'instagram')
        self.assertEqual(r['last_touch'][0]['source'],'youtube')
        self.assertEqual(r['last_touch'][0]['net'],4200)
        self.assertEqual(r['payments'][1]['lines'][0]['refunded_minor'],300)
        self.assertEqual(sum(p['net'] for p in r['products']), t['net'])

    def test_no_missing_stage_inference_and_separate_long_form(self):
        v = self.visit(seq=['landing_view','card_started','result_viewed','card_created','offer_viewed'])
        self.pay(self.store(v))
        self.store(self.visit(seq=['landing_view'],route='newcard'))
        r = self.report()
        self.assertEqual(r['funnel']['results'], 0)
        self.assertEqual(r['funnel']['gaps'], 1)
        self.assertEqual(r['funnel']['payers'], 0)
        self.assertEqual(r['totals']['new_payers'], 1)
        self.assertEqual(r['totals']['cohort_payers'], 1)
        self.assertEqual({x['route']:x['leads'] for x in r['routes']},{'guest_skip':0,'newcard':1})

    def test_same_customer_two_devices_paid_only_once(self):
        self.pay(self.store(self.visit()))
        second = self.visit('tiktok','ro',at=START+DAY)
        self.pay(self.store(second,START+DAY+10),pid='two',at=START+DAY+30)
        r = self.report()
        self.assertEqual((r['funnel']['visitors'],r['funnel']['payers']), (1,1))
        self.assertEqual(r['totals']['net'],1000)
        self.assertEqual(r['sources'][0]['source'],'instagram')
        self.assertEqual(r['sources'][0]['net'],1000)
        later = self.report(start='2026-10-02')
        self.assertIsNone(later['funnel']['visitors'])
        self.assertEqual(later['totals']['repeat_payments'],1)

    def test_late_and_unknown_hour_do_not_inflate_cac(self):
        for i,delay in enumerate((29,30,35)):
            cid = 'client'+str(i)
            self.pay(self.store(self.visit()),pid=cid,customer=cid,at=START+40*DAY,
                     day=report._day(START+delay*DAY))
        self.expense()
        r = self.report()
        self.assertEqual(r['funnel']['payers'],1)
        self.assertEqual(r['totals']['unknown_window'],1)
        self.assertEqual(r['totals']['cac'],250)
        self.assertEqual(r['totals']['new_payers'],2)
        self.assertEqual(self.report(start='2026-11-01',end='2026-11-30')['totals']['new_payers'],1)

    def test_local_midnight_and_range(self):
        self.store(self.visit(at=stamp('2026-09-30T23:59:59')),stamp('2026-10-01T00:00:10'))
        self.store(self.visit(at=stamp('2026-10-01T00:00')),stamp('2026-10-01T00:00:10'))
        self.assertEqual(self.report()['funnel']['visitors'],1)
        for a,b in [('2026-01-02','2026-01-01'),('x','2026-12-31'),
                    ('2026-01-01','2027-01-02'),('2026-02-30','2026-02-01')]:
            self.assertRaises(ValueError,self.report,a,b)

    def test_language_switch_and_last_non_direct_snapshot_at_paid_intake(self):
        first = self.visit('instagram','ru',seq=['landing_view','example_view','card_started'])
        funnel.record(self.db, funnel.decode(first,START+3,start=True,sandbox=True))
        other = self.visit('instagram','ro',seq=['card_created','result_viewed','offer_viewed'],
                           visitor=first['visitor_id'],card=first['card_id'],at=START+4,last='youtube')
        self.pay(self.store(other))
        additional = self.visit('instagram','en',visitor=first['visitor_id'],at=START+90,last='tiktok')
        self.store(additional,START+100)
        r = self.report()
        self.assertEqual(len(r['languages']),1)
        self.assertEqual(r['languages'][0]['locale'],'ru')
        self.assertEqual(r['languages'][0]['net'],500)
        self.assertEqual(r['last_touch'][0]['source'],'youtube')
        self.assertEqual(r['last_touch'][0]['payers'],1)
        self.assertEqual(r['funnel']['leads'],1)
        self.assertEqual(r['funnel']['payers'],1)

    def test_unknown_payment_and_refund_in_later_month(self):
        self.pay(self.store(None))
        ledger.post(self.db,dict(operation='refund',confirmed=True,refund_id='refund',payment_id='one',
                    line_id='a',amount_minor=300,date='2026-11-01'),START+40*DAY)
        r=self.report()
        self.assertEqual(r['totals']['net'],500)
        self.assertEqual(r['totals']['unlinked_payments'],1)
        self.assertEqual(r['sources'][0]['source'],'unknown')
        self.assertIsNone(r['funnel']['visitors'])
        r=self.report('2026-11-01','2026-11-30')
        self.assertEqual(r['products'][0]['net'],-300)
        self.assertEqual(r['totals']['new_payers'],0)
        self.assertEqual(r['totals']['net'],-300)

    def test_campaign_spend_missing_for_one_group(self):
        self.expense()
        self.pay(self.store(self.visit()))
        self.store(self.visit(campaign='another'))
        r=self.report()
        self.assertIsNone(r['totals']['cac'])
        self.assertIsNone(r['sources'][0]['cac'])
        by_campaign={row['campaign']:row['cac'] for row in r['campaigns']}
        self.assertEqual(by_campaign, {'promo':250,'another':None})
