"""Offline checks using the real HTTP handlers, a temporary database and a fake bot."""
from datetime import datetime
from http.cookies import SimpleCookie
import json
import os
import re
import time
import uuid
from unittest.mock import patch
from zoneinfo import ZoneInfo
from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application
from scena_web import funnel
from scena_web.funnel_owner import Owner
from scena_web.intake import intake_routes
from scena_web.domain_redirect import with_legacy_redirects
from scena_web.newcard import newcard_routes
if __package__:
    from . import test_intake
else:
    import test_intake


def uid():
    return str(uuid.uuid4())


def envelope(source='instagram',lang='ru'):
    now=int(time.time()*1000)
    touch=dict(source=source,medium='paid_social',campaign='spring',content=lang+'_a',term='')
    events=[dict(id=uid(), name=k,at=now-100+i) for i,k in enumerate(
        ('landing_view','example_view','card_started','card_created','result_viewed','offer_viewed','offer_selected'))]
    events[1]['example_id']='mb_studio'
    for e in events[-2:]:
        e['product']='card'
    return dict(visitor_id=uid(),session_id=uid(),card_id=uid(),consent=True,locale=lang,route='home',
                first=touch.copy(),last=touch.copy(),events=events)


class FunnelHTTP(AsyncHTTPTestCase):
    def get_app(self):
        test_intake.IntakeTests.get_app(self)
        self.jar={}
        self.day=datetime.now(ZoneInfo('Europe/Chisinau')).date().isoformat()
        self.report='/api/funnel/report?start='+self.day+'&end='+self.day
        service=(self.store,self.telegram)
        return with_legacy_redirects(Application([*newcard_routes(),*intake_routes(service)]))

    def request(self,path,data=None,headers=None,status=200,host='scena.life',ip='192.0.2.5'):
        values={'Host':host,'Origin':'https://scena.life','Content-Type':'application/json',
                'X-Vercel-Forwarded-For':ip,'Cookie':'; '.join(k+'='+v for k,v in self.jar.items())}
        values.update(headers or {})
        with patch.dict(os.environ,{'VERCEL':'1'}),patch('scena_web.intake.services',return_value=(self.store,self.telegram)):
            r=self.fetch(path,method='POST' if data is not None else 'GET',headers=values,
                         body=json.dumps(data) if data is not None else None,follow_redirects=False)
        self.assertEqual(r.code,status,(path,r.code,r.body[:100]))
        for header in r.headers.get_list('Set-Cookie'):
            for key,v in SimpleCookie(header).items():
                self.jar[key]=v.value
        if r.headers.get('Content-Type','').startswith('application/json'):
            return json.loads(r.body)
        return r

    def signin(self):
        # Simulate the existing first factor only. OTP creation, verification and
        # the operator session still use the actual code and database.
        async def login(handler):
            handler.admin='local-first-factor'
            return True
        auth=patch.object(Owner,'login',login)
        auth.start()
        self.addCleanup(auth.stop)
        self.request(self.report,status=403)
        self.request('/api/funnel/issue',{})
        pin=re.search(r'\b[0-9]{8}\b',self.telegram.text)[0]
        self.request('/api/funnel/issue',{},status=429)
        self.request('/api/funnel/verify',{'pin':'00000000' if pin!='00000000' else '00000001'},status=403)
        self.request('/api/funnel/verify',{'pin':pin})
        self.request('/api/funnel/verify',{'pin':pin},status=400)
        self.assertIn(b'html',self.request('/analytics/').body)

    def submit(self,packet,body=None,index=1):
        body=body or test_intake.payload()
        headers={'X-Scena-Funnel':json.dumps(packet)}
        a=self.request('/api/intake/start',body,headers,ip=f'192.0.2.{index}')
        self.assertFalse(a['stored'])
        second=envelope('youtube','en')
        retry=self.request('/api/intake/start',body,{'X-Scena-Funnel':json.dumps(second)},ip=f'192.0.2.{index}')
        self.assertEqual(a,retry)
        url='/api/intake/'+body['id']+'/send'
        token={'Authorization':'Bearer '+a['uploadToken']}
        r=self.request(url,{},token)
        self.assertTrue(r['stored'])
        self.assertEqual(self.request(url,{},token),r)
        return body['id'],r

    def pay(self,key,i=1):
        data=dict(operation='payment',date=self.day,confirmed=True,payment_id='receipt-'+str(i),
                  order_id='order-'+str(i),customer_id='visitor-'+str(i),intake_id=key,
                  lines=[dict(product_code='card',line_id='item',amount_minor=100)])
        out=self.request('/api/funnel/ledger',data)
        self.assertEqual(out['event'],'payment_confirmed')
        self.assertFalse(out['duplicate'])
        self.assertTrue(self.request('/api/funnel/ledger',data)['duplicate'])

    def test_session_and_failure_handling(self):
        self.request('/api/funnel/ledger',{},status=401)
        self.request('/analytics/',status=302)
        self.request(self.report,status=401)
        self.request('/api/funnel/events',envelope(),{'Origin':'https://other.invalid'},status=403)
        self.signin()
        packet=envelope()
        self.telegram.result=('uncertain',None)
        key,r=self.submit(dict(packet,product='card'))
        self.assertFalse(r['delivered'])
        self.assertIsNone(self.request(self.report)['totals']['net'])
        self.pay(key)
        report=self.request(self.report)
        self.assertEqual(report['totals']['net'],100)
        self.assertIsNone(report['totals']['cac'])
        self.assertEqual(report['funnel']['payers'],1)
        self.assertEqual(report['funnel']['delivered'],0)
        self.assertNotIn('@test_scena',json.dumps(report))
        self.request('/api/funnel/logout',{})
        self.request(self.report,status=403)

    def test_opt_out_and_qa(self):
        event=envelope()
        self.request('/api/funnel/events',dict(event,consent=False),status=400)
        self.request('/api/funnel/events',dict(event,contact='discard'),status=400)
        event['events'][0]['name']='payment_confirmed'
        self.request('/api/funnel/events',event,status=400)
        e=envelope()
        e['first']['campaign']='scena_qa_do_not_count'
        self.assertFalse(self.request('/api/funnel/events',e)['accepted'])
        self.signin()
        key,_=self.submit(e)
        self.assertIsNone(self.store.run(lambda db:db.execute('SELECT 1 FROM intake_attribution WHERE intake_id=?',(key,)).fetchone()))
        key,_=self.submit({'email':'discard-me'})
        self.assertEqual(self.request(self.report)['totals']['unattributed'],2)
        self.assertIsNone(self.store.run(lambda db:db.execute('SELECT 1 FROM funnel_events').fetchone()))

    def test_readiness(self):
        self.assertEqual(self.request('/api/funnel/status'),{'ready':False})
        with patch('scena_web.intake.services',return_value=(self.store,self.telegram)), \
             patch.dict(os.environ,{'VERCEL_ENV':'preview','SCENA_WEB_TESTING':'0'}):
            funnel.initialize_pilot()
            self.assertFalse(self.path.exists() and self.path.stat().st_size)
            os.environ['VERCEL_ENV']='production'
            funnel.initialize_pilot()
            funnel.initialize_pilot()
        self.assertEqual(self.request('/api/funnel/status'),{'ready':True})
        for table in ('intake','funnel_events','funnel_payments','funnel_operator'):
            self.assertFalse(self.store.run(lambda db:db.execute('SELECT 1 FROM '+table).fetchone()))

    def test_routes(self):
        for path in ('/', '/ru/', '/en/', '/newcard'):
            self.assertNotIn(b'src="/api/funnel/client.js"',self.request(path).body)
            for channel in ('instagram','tiktok','youtube'):
                markup=self.request(path+'?utm_source='+channel).body
                self.assertEqual(markup.count(b'src="/api/funnel/client.js"'),1)
            self.assertIn(b'src="/api/funnel/client.js"',self.request(path,headers={'Cookie':'scena_metrics=1'}).body)
        for lang,target in [('ro','/'),('en','/en/')]:
            r=self.request('/newcard?lang='+lang+'&ttclid=example&utm_source=tiktok&admin=1',status=302)
            self.assertEqual(r.headers['Location'],target+'?ttclid=example&utm_source=tiktok#anketa')
        self.assertNotIn(b'/api/funnel/client.js',self.request('/my-card/?utm_source=instagram').body)
        self.assertNotIn(b'/api/funnel/client.js',self.request('/newcard?utm_source=instagram',host='preview.vercel.app').body)
        with patch.dict(os.environ,{'SCENA_FUNNEL_DISABLED':'1'}):
            self.request('/api/funnel/events',envelope(),status=404)
            self.assertNotIn(b'/api/funnel/client.js',self.request('/ru/?utm_source=instagram').body)

    def test_full_matrix(self):
        self.signin()
        i=0
        for channel in ('instagram','tiktok','youtube'):
            for lang in ('ru','ro','en'):
                i+=1
                context=envelope(channel,lang)
                for _ in range(2):
                    self.assertTrue(self.request('/api/funnel/events',context)['accepted'])
                key,_=self.submit(dict(context,product='card'),index=i)
                self.pay(key,i)
        result=self.request(self.report)
        self.assertEqual(result['totals']['net'],900)
        self.assertEqual(result['totals']['new_payers'],9)
        self.assertEqual(len(result['matrix']),9)
        self.assertTrue(all(r['payers']==r['visitors']==r['delivered']==1 for r in result['matrix']))
        self.assertEqual(self.store.run(lambda db:db.execute('SELECT count(*) FROM funnel_events').fetchone()[0]),63)

