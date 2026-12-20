"""First-party, opt-in campaign pilot. No bootstrapping of salon data or form answers."""
import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import re
import time
import uuid

from tornado.web import HTTPError

from .intake import IntakeHandler

ROOT = Path(__file__).parent
SOURCES = ('instagram', 'tiktok', 'youtube', 'organic', 'card', 'direct', 'unknown', 'other')
CHANNELS = SOURCES[:5]
EVENTS = ('landing_view', 'example_clicked', 'example_view', 'card_started', 'card_created',
          'result_viewed', 'html_exported', 'offer_viewed', 'offer_selected', 'intake_failed')
PRODUCTS = ('card', 'site', 'booking')
ATTR = ('source','medium','campaign','content','term')
FIELDS = ('visitor_id','session_id','card_id','locale','route','first','last','events','consent')
NAMES = 'visitor_id,session_id,card_id,locale,route,source,medium,campaign,content,term,last_source,last_medium,last_campaign,last_content,last_term'
COLUMNS = ','.join(c+' TEXT NOT NULL' for c in NAMES.split(','))
SCHEMA = [
    f"""CREATE TABLE IF NOT EXISTS funnel_events(
      event_id TEXT PRIMARY KEY,name TEXT NOT NULL,at REAL NOT NULL,received REAL NOT NULL,
      {COLUMNS},product TEXT,example_id TEXT,code TEXT)""",
    "CREATE INDEX IF NOT EXISTS funnel_visitor_time ON funnel_events(visitor_id,name,at)",
    "CREATE INDEX IF NOT EXISTS funnel_visit ON funnel_events(at)",
    f"""CREATE TABLE IF NOT EXISTS intake_attribution(
      intake_id TEXT PRIMARY KEY, {COLUMNS}, product TEXT,stored REAL,delivered REAL)""",
    "CREATE INDEX IF NOT EXISTS funnel_first ON intake_attribution(visitor_id,stored)",
    """CREATE TABLE IF NOT EXISTS funnel_bucket(
       bucket TEXT PRIMARY KEY,n INTEGER NOT NULL, expires INTEGER NOT NULL)""",
]
log = logging.getLogger(__name__)


def enabled():
    return os.getenv('SCENA_FUNNEL_DISABLED') != '1'


def inject(markup):
    """The first CSP belongs to the home page. Do not modify the exported HTML's CSP."""
    markup = markup.replace(b"script-src 'unsafe-inline';",
                            b"script-src 'unsafe-inline' https://scena.life/api/funnel/client.js;", 1)
    return markup.replace(b'</head>', b'<script defer referrerpolicy="no-referrer" src="/api/funnel/client.js"></script></head>', 1)


def pilot(handler, markup):
    if not enabled() or handler.request.host_name.lower() != 'scena.life':
        return markup
    handler.set_header('Vary', 'Cookie')
    keys = [v for k,vs in handler.request.query_arguments.items() if k.lower()=='utm_source' for v in vs]
    if handler.get_cookie('scena_metrics') == '1' or any(v.lower() in (b'instagram',b'tiktok',b'youtube',b'card',b'organic') for v in keys):
        handler.set_header('Cache-Control', 'private, no-store')
        return inject(markup)
    return markup


def check(ok):
    if not ok:
        raise ValueError('invalid measurement')


def touch(obj):
    check(type(obj) is dict and not set(obj)-set(ATTR) and obj.get('source') in SOURCES)
    result = [obj.get(k,'') for k in ATTR]
    for item in result:
        check(type(item) is str and re.fullmatch('[a-z0-9_-]{0,60}',item)
              and not re.search(r'(?:\d[-_]*){7}',item))
    return result


def identity(value):
    check(type(value) is str and str(uuid.UUID(value,version=4))==value)
    return value


def decode(body, now, *, start=False, sandbox=False):
    """Only browser steps can be supplied by a visitor. Financial status has no wire field."""
    check(type(body) is dict and set(FIELDS)<=set(body) and set(body)-set(FIELDS)<=({'product'} if start else set()))
    check(body['consent'] is True and body['route'] in ('home','newcard') and body['locale'] in ('ru','ro','en'))
    first,last = touch(body['first']),touch(body['last'])
    if not sandbox and any(v[2].startswith('scena_qa_') for v in (first,last)):
        return None
    ids = [identity(body[k]) for k in FIELDS[:3]]
    shared = (*ids,body['locale'],body['route'],*first,*last)
    check(type(body['events']) is list and (start or body['events']) and len(body['events'])<=20)
    seen = set()
    events = []
    for e in body['events']:
        check(type(e) is dict and set(e)<=set(('id','name','at','product','example_id','code')))
        name=e.get('name')
        check(name in EVENTS and type(e.get('at')) is int)
        event_id=identity(e.get('id'))
        check(event_id not in seen)
        seen.add(event_id)
        at=e['at']/1000
        check(now-86400<=at<=now+300)
        product,example,code=e.get('product'),e.get('example_id'),e.get('code')
        check(product in PRODUCTS if name.startswith('offer_') else product is None)
        check(example=='mb_studio' if name.startswith('example_') else example is None)
        check(code in ('invalid_form','invalid_contact','invalid_photo','photo_too_large','rate_limited') if name=='intake_failed' else code is None)
        events.append((event_id,name,min(at,now),now,*shared,product,example,code))
    check(body.get('product') in (*PRODUCTS,None))
    return shared,events,body.get('product')


def attribution(raw):
    if not enabled() or not raw or len(raw)>6000:
        return None
    try:
        return decode(json.loads(raw),time.time(),start=True)
    except (ValueError,TypeError,OverflowError,RecursionError):
        return None


@contextlib.contextmanager
def transaction(db):
    db.execute('BEGIN IMMEDIATE')
    try:
        yield
        db.execute('COMMIT')
    except BaseException:
        try:
            db.execute('ROLLBACK')
        except Exception:
            pass
        raise


def init(store,db):
    if not getattr(store,'funnel_initialized',False):
        for sql in SCHEMA:
            db.execute(sql)
        store.funnel_initialized=True


def record(db, data, intake_id=None):
    shared,events,product=data
    if events:
        marks='('+','.join('?'*len(events[0]))+')'
        db.execute(f'INSERT OR IGNORE INTO funnel_events(event_id,name,at,received,{NAMES},product,example_id,code) VALUES '+
                   ','.join([marks]*len(events)),tuple(x for e in events for x in e))
    if intake_id:
        db.execute(f'INSERT OR IGNORE INTO intake_attribution(intake_id,{NAMES},product) VALUES ('+
                   ','.join('?'*(2+len(shared)))+')',(intake_id,*shared,product))


def bind(store, db, data, identifier):
    # Called only for a newly reserved UUID, before the client can obtain its upload token.
    if data:
        try:
            init(store,db)
            with transaction(db):
                record(db,data,identifier)
        except Exception as exc:
            log.warning("Optional attribution unavailable (%s)", type(exc).__name__)


def transition(store,db,action,key,column):
    """Use a single commit for the state transition and its linked receipt.
    Never repeat a delivery. If metrics are down the canonical intake still takes priority.
    """
    if not enabled():
        return action(db)
    if not getattr(store,'funnel_initialized',False):
        try:
            exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='intake_attribution'").fetchone()
        except Exception:
            exists=False
        if not exists:
            return action(db)
    with transaction(db):
        result=action(db)
        if result:
            try:
                db.execute('UPDATE intake_attribution SET '+column+'=? WHERE intake_id=? AND '+column+' IS NULL',
                           (time.time(),key))
            except Exception as exc:
                log.warning("Receipt mirror unavailable (%s)",type(exc).__name__)
        return result


def collect(store,data,ip):
    now=int(time.time())
    bucket=hmac.new(store.config.blob.encode(),f'analytics:{now//600}:{ip}'.encode(),hashlib.sha256).hexdigest()
    def persist(db):
        init(store,db)
        with transaction(db):
            db.execute('DELETE FROM funnel_bucket WHERE expires<?',(now,))
            ok=db.execute("""INSERT INTO funnel_bucket VALUES (?,1,?) ON CONFLICT(bucket) DO UPDATE SET n=n+1
                             WHERE n<180 RETURNING n""",(bucket,now+600)).fetchone()
            if not ok:
                return False
            record(db,data)
            return True
    return store.run(persist)


def schema_ready(db):
    from . import funnel_ledger, funnel_report
    if not funnel_report.ZONE:
        return False
    names={'intake','intake_photos','funnel_operator'}
    names.update(sql.split('EXISTS ',1)[1].split('(',1)[0].split()[0]
                 for sql in [*SCHEMA,*funnel_ledger.SCHEMA])
    found={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table','index')")}
    return names <= found


def initialize_pilot():
    """Add only missing objects in the dedicated intake DB, never in a salon."""
    if not enabled() or os.getenv('VERCEL_ENV')!='production' or os.getenv('SCENA_WEB_TESTING')=='1':
        return
    try:
        from .intake import services
        from .funnel_owner import provision
        store,_=services()
        if not store.config.configured():
            return
        with contextlib.closing(store._connect()) as db:
            if schema_ready(db):
                store.funnel_initialized=store.operator_initialized=True
                return
        store.run(lambda db:provision(store,db))
    except Exception as exc:
        log.warning("Campaign bootstrap deferred (%s)",type(exc).__name__)


def ready(store):
    if not store.config.configured():
        return False
    try:
        with contextlib.closing(store._connect()) as db:
            return schema_ready(db)
    except Exception:
        return False


class Campaign(IntakeHandler):
    def prepare(self):
        if self.request.host_name.lower()!='scena.life' or not enabled():
            raise HTTPError(404)

    def write_error(self,status_code,**kwargs):
        self.finish({'error':'unavailable' if status_code>=500 else 'request_rejected'})

    def json_body(self):
        self.origin()
        if len(self.request.body)>16384:
            raise HTTPError(413)
        return self.body()


class Status(Campaign):
    async def get(self):
        self.finish({'ready':await asyncio.to_thread(ready,self.store)})


class Client(Campaign):
    def get(self):
        self.set_header('Content-Type','text/javascript; charset=utf-8')
        self.finish((ROOT/'funnel_client.js').read_bytes())


class Measure(Campaign):
    async def post(self):
        if not self.store.config.configured():
            raise HTTPError(503)
        try:
            data=decode(self.json_body(),time.time())
        except (ValueError,TypeError,RecursionError,OverflowError):
            raise HTTPError(400) from None
        if not data:
            return self.finish({'accepted':False,'excluded':'qa'})
        ip=self.request.headers.get('X-Vercel-Forwarded-For','').split(',')[0].strip() if os.getenv('VERCEL') else self.request.remote_ip
        if not ip or not await asyncio.to_thread(collect,self.store,data,ip):
            raise HTTPError(429)
        self.finish({'accepted':True})


def routes(service=None):
    from .funnel_owner import owner_routes
    options={'service':service}
    return [(r'/api/funnel/status',Status,options),
            (r'/api/funnel/client\.js',Client,options),
            (r'/api/funnel/events',Measure,options),*owner_routes(options)]

