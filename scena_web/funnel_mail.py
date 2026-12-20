"""Private, production-only owner mail. No caller-supplied recipients or messages."""
import asyncio
from datetime import datetime, time as wall, timedelta, timezone
import hashlib
import hmac
import json
import logging
import os
import time

from tornado.httpclient import AsyncHTTPClient, HTTPRequest
from tornado.web import RequestHandler

from . import funnel, intake
from .funnel_alerts import alerts
from .funnel_digest import build_digest
from .funnel_report import ZONE

LOG = logging.getLogger(__name__)
TEST = 'test:261220-a8k7'
DAILY = wall(8, 30)
INTERVAL = 300
WAKE = asyncio.Event()
_LOCK = asyncio.Lock()
_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS funnel_mail_clock(
      slot INTEGER PRIMARY KEY CHECK(slot=1), activated REAL NOT NULL,
      scan REAL NOT NULL DEFAULT 0, heartbeat REAL NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS funnel_mail_queue(
      ref TEXT PRIMARY KEY, queued REAL NOT NULL, body TEXT, due REAL, accepted REAL,
      attempts INTEGER NOT NULL DEFAULT 0, next_try REAL NOT NULL DEFAULT 0,
      first_try REAL, lease REAL, problem TEXT)""",
    """CREATE INDEX IF NOT EXISTS funnel_mail_pending ON funnel_mail_queue(accepted,next_try)""",
)


def enabled():
    return (os.getenv('VERCEL_ENV') == 'production' and os.getenv('SCENA_WEB_TESTING') != '1'
            and os.getenv('SCENA_MAIL_DISABLED') != '1' and funnel.enabled()
            and all(os.getenv(k,'').strip() for k in
                    ('SCENA_REPORT_TO','RESEND_FROM_EMAIL','RESEND_API_KEY','CRON_SECRET')))


def wake():
    if enabled():
        WAKE.set()


def init(db, now):
    for sql in _SCHEMA:
        db.execute(sql)
    db.execute("INSERT OR IGNORE INTO funnel_mail_clock(slot,activated) VALUES(1,?)",(now,))


def daily_times(activated, now):
    """Build after 06:00 local and schedule for 08:30 even if the container scales down.
    Allow bounded catch-up on restarts. No historical deliveries before activation.
    """
    local=datetime.fromtimestamp(now,ZONE)
    for back in (2,1,0):
        d=local.date()-timedelta(days=back)
        due=datetime.combine(d,DAILY,ZONE).timestamp()
        if due>=activated and (back or local.hour>=6):
            yield (d-timedelta(days=1)).isoformat(),due


def enqueue(db, ref, subject, text, now, due=None):
    payload={'subject':subject,'text':text}
    db.execute("""INSERT OR IGNORE INTO funnel_mail_queue(ref,queued,body,due)
                  VALUES(?,?,?,?)""",(ref,now,json.dumps(payload,ensure_ascii=False),due))


def scan(db, now, max_bytes):
    activated,prev=db.execute('SELECT activated,scan FROM funnel_mail_clock WHERE slot=1').fetchone()
    def known(key):
        return db.execute('SELECT 1 FROM funnel_mail_queue WHERE ref=?',(key,)).fetchone()
    if not known(TEST):
        date=datetime.fromtimestamp(now,ZONE).strftime('%d.%m.%Y %H:%M')
        enqueue(db,TEST,'SCENA.LIFE · Проверка уведомлений · SCENA-CHECK-261220-A8K7',
                f'Проверка отправки из SCENA.LIFE · {date} по Кишинёву.\n\n'
                'Ежедневный отчёт за предыдущие сутки назначен на 08:30 по Кишинёву. '
                'Срочные уведомления приходят отдельно.\n\n'
                'Это служебная проверка. Заявки и платежи не создавались.\n'
                'Кабинет владельца · https://scena.life/analytics/\n'
                'Контрольная метка SCENA-CHECK-261220-A8K7',now)
    existing={row[0] for row in db.execute(
        "SELECT ref FROM funnel_mail_queue WHERE queued>=? OR ref LIKE 'capacity:%'",(prev-3*86400,))}
    events=alerts(db,max(activated,prev-2*86400),now,max_bytes)
    levels={ref.rsplit(':',1)[0]:ref.rsplit(':',1)[1] for ref,_,_ in events if ref.startswith('capacity:')}
    # Re-arm each storage threshold only after capacity is restored.
    for ref in existing:
        if ref.startswith('capacity:'):
            resource,level=ref.rsplit(':',1)
            if resource not in levels or (level=='95' and levels[resource]=='80'):
                db.execute('DELETE FROM funnel_mail_queue WHERE ref=? AND accepted IS NOT NULL',(ref,))
    for ref,subject,text in events:
        if ref not in existing:
            if ref.startswith('capacity:') and ref.endswith(':95'):
                # A direct jump to 95% should not trigger an 80% alert as usage drops.
                db.execute("""INSERT OR IGNORE INTO funnel_mail_queue(ref,queued,accepted)
                              VALUES(?,?,?)""",(ref[:-2]+'80',now,now))
            enqueue(db,ref,subject,text,now)
    db.execute("UPDATE funnel_mail_clock SET scan=max(scan,?) WHERE slot=1",(now,))
    for day,due in daily_times(activated,now):
        ref='daily:'+day
        if not known(ref):
            subject,text=build_digest(db,day,now)
            stamp=datetime.fromtimestamp(now,ZONE).strftime('%d.%m.%Y %H:%M')
            text+=f'\nДанные на {stamp} по Кишинёву.'
            enqueue(db,ref,subject,text,now,due)


    # One owner-requested snapshot. No additional routes or daily scheduler changes.
    local=datetime.fromtimestamp(now,ZONE)
    once='owner-snapshot:2026-12-20:v1'
    if (enabled() and local.date().isoformat()=='2026-12-20'
            and not known(once) and db.execute(
                'SELECT 1 FROM funnel_mail_queue WHERE ref=? AND accepted IS NOT NULL',(TEST,)).fetchone()):
        _,body=build_digest(db,'2026-12-20',now,intraday=True)
        stamp=local.strftime('%H:%M')
        title=f'SCENA.LIFE · 20.12.2026 · на {stamp}'
        body=body.replace('SCENA.LIFE · 20.12.2026 · Кишинёв',
            title+' по Кишинёву\nПромежуточный отчёт. Рекламные события учитываются с момента запуска аналитики вечером 20 декабря. '
            'Сравнение с 19 декабря неполное.\n',1)
        body=body.replace('За сутки · в скобках 19.12.2026','На время среза · в скобках 19.12.2026')
        body=body.replace('за сутки','к моменту отчёта')
        enqueue(db,once,title,body,now)


def claim(db, now):
    # Atomic across replicas. Reuse the exact request body on ambiguous transport errors.
    row=db.execute("""UPDATE funnel_mail_queue SET attempts=attempts+1,lease=?,next_try=?,
        first_try=COALESCE(first_try,?) WHERE ref=(SELECT ref FROM funnel_mail_queue
        WHERE accepted IS NULL AND next_try<=? AND (first_try IS NULL OR first_try>?)
        ORDER BY queued,ref LIMIT 1)
        RETURNING ref,body,due,attempts,first_try""",
        (now,now+90,now,now,now-23*3600)).fetchone()
    if not row:
        return None
    ref,encoded,due,attempts,first=row
    payload=json.loads(encoded)
    if due and due>first+60:
        payload['scheduled_at']=datetime.fromtimestamp(due,timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    elif due and due>first:
        # Very close to the deadline, hold instead of submitting a past scheduled time.
        db.execute("""UPDATE funnel_mail_queue SET next_try=?,first_try=NULL,lease=NULL
                      WHERE ref=? AND lease=?""",(due,ref,now))
        return None
    return ref,payload,attempts,now


def finish(db,item,now,problem):
    ref,_,attempts,lease=item
    if problem is None:
        db.execute("""UPDATE funnel_mail_queue SET accepted=?,body=NULL,problem=NULL,lease=NULL
                      WHERE ref=? AND lease=? AND accepted IS NULL""",(now,ref,lease))
    else:
        delay=min(1800,30*2**min(attempts-1,6))
        db.execute("""UPDATE funnel_mail_queue SET problem=?,next_try=?,lease=NULL
                      WHERE ref=? AND lease=? AND accepted IS NULL""",(problem,now+delay,ref,lease))


async def deliver(ref,body):
    if not enabled():
        return 'disabled'
    dest=os.environ['SCENA_REPORT_TO'].strip()
    sender=os.environ['RESEND_FROM_EMAIL'].strip()
    key='scena-owner-'+hashlib.sha256(ref.encode()).hexdigest()
    request=HTTPRequest('https://api.resend.com/emails',method='POST',request_timeout=12,
        connect_timeout=5,follow_redirects=False,headers={
        'Authorization':'Bearer '+os.environ['RESEND_API_KEY'].strip(),
        'User-Agent':'SCENA-Owner-Mail/1.0','Content-Type':'application/json','Idempotency-Key':key},
        body=json.dumps({**body,'from':sender,'to':[dest]},ensure_ascii=False).encode())
    try:
        result=await AsyncHTTPClient().fetch(request,raise_error=False)
        if result.code in (200,201,202) and json.loads(result.body).get('id'):
            return None
        return 'provider-'+str(result.code)
    except Exception:
        return 'transport'


def state(db,now):
    row=db.execute('SELECT activated,heartbeat FROM funnel_mail_clock WHERE slot=1').fetchone()
    if not row:
        return False
    activated,beat=row
    sent=db.execute("SELECT accepted FROM funnel_mail_queue WHERE ref=?",(TEST,)).fetchone()
    if not sent or not sent[0] or beat<now-20*60:
        return False
    if db.execute("SELECT 1 FROM funnel_mail_queue WHERE accepted IS NULL AND queued<? LIMIT 1",
                  (now-15*60,)).fetchone():
        return False
    for day,due in daily_times(activated,now):
        if now>=due+600 and not db.execute(
                'SELECT 1 FROM funnel_mail_queue WHERE ref=? AND accepted IS NOT NULL',
                ('daily:'+day,)).fetchone():
            return False
    return True


async def run_once():
    if not enabled():
        return False
    async with _LOCK:
        try:
            store,_=intake.services()
            if not store.config.configured():
                return False
            async def run(action):
                return await asyncio.to_thread(store.run,action)
            if not getattr(store,'mail_initialized',False):
                from .funnel_owner import provision
                def initialize(db):
                    provision(store,db)
                    init(db,time.time())
                await run(initialize)
                store.mail_initialized=True
            success=True
            try:
                await run(lambda db:scan(db,time.time(),store.config.max_bytes))
            except Exception as exc:
                LOG.warning('SCENA mail scan deferred (%s)',type(exc).__name__)
                success=False
            for _ in range(12):
                item=await run(lambda db:claim(db,time.time()))
                if not item:
                    break
                problem=await deliver(item[0],item[1])
                await run(lambda db:finish(db,item,time.time(),problem))
                if problem:
                    LOG.warning('SCENA owner email deferred (%s)',problem)
                    break
                await asyncio.sleep(0.65)
            if success:
                await run(lambda db:db.execute(
                    'UPDATE funnel_mail_clock SET heartbeat=? WHERE slot=1',(time.time(),)))
            return success and await run(lambda db:state(db,time.time()))
        except Exception as exc:
            LOG.warning('SCENA mail worker deferred (%s)',type(exc).__name__)
            return False


async def worker():
    if not enabled():
        return
    while enabled():
        WAKE.clear()
        ok=await run_once()
        try:
            await asyncio.wait_for(WAKE.wait(),timeout=INTERVAL if ok else 45)
            await asyncio.sleep(1)
        except asyncio.TimeoutError:
            pass


class Base(RequestHandler):
    def set_default_headers(self):
        self.set_header('Cache-Control','private, no-store')
        self.set_header('X-Robots-Tag','noindex, nofollow')

    def log_exception(self,typ,value,tb):
        LOG.warning('SCENA mail check failed (%s)',typ.__name__)


class Health(Base):
    async def get(self):
        ok=False
        if enabled():
            store,_=intake.services()
            if getattr(store,'mail_initialized',False):
                try:
                    ok=await asyncio.to_thread(store.run,lambda db:state(db,time.time()))
                except Exception:
                    pass
        self.finish({'ready':ok,'local_time':'08:30','timezone':'Europe/Chisinau'})


class Daily(Base):
    async def get(self):
        secret=os.getenv('CRON_SECRET','')
        auth=self.request.headers.get('Authorization','')
        if not enabled() or not secret or not hmac.compare_digest(auth.encode(),('Bearer '+secret).encode()):
            self.set_status(401)
            return self.finish({'error':'unauthorized'})
        ok=await run_once()
        self.set_status(200 if ok else 503)
        self.finish({'ready':ok})
