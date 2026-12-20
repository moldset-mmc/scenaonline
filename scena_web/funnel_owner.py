"""Operator-only report and manual reconciliation on the exact platform host.
A web login alone cannot give a salon account access to the platform ledger.
A second step is explicitly requested from the configured private intake chat.
"""
import asyncio
import hashlib
import hmac
import secrets
import time
from tornado.web import HTTPError
from .funnel import Campaign, ROOT, init, transaction

OPERATOR = '__Host-scena_operator'
CHALLENGE = '__Host-scena_verify'
AUTH_SQL = """CREATE TABLE IF NOT EXISTS funnel_operator(
    slot INTEGER PRIMARY KEY CHECK(slot=1), issued INTEGER, challenge TEXT,
    pin TEXT, remaining INTEGER, session TEXT, expires INTEGER)"""
POLICY = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
          "connect-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'")
VERIFY = """<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SCENA.LIFE · Вход в аналитику</title><style>
body{background:#f7f5f2;color:#312336;font:16px/1.5 system-ui;margin:20px}
main{max-width:440px;margin:12vh auto;background:white;border:1px solid #e7e1e4;border-radius:18px;padding:24px}
button,input{font:inherit;padding:10px 14px;border:1px solid #c6bec5;border-radius:8px;margin:4px 0}
button{color:white;background:#492542;cursor:pointer}h1{line-height:1.1}button:disabled{opacity:.5}
small{color:#734657}input{width:9em}label{display:block;margin-top:16px}</style>
<main><small>SCENA.LIFE · ДОСТУП ВЛАДЕЛЬЦА</small><h1>Аналитика и оплаты</h1>
<p>Для входа запросите код в личном чате с ботом заявок SCENA. Он действует 5 минут. Вводите его только на этой странице.</p>
<button id="issue">Отправить код в Telegram</button>
<form><label for="pin">Восемь цифр</label>
<input id="pin" inputmode="numeric" autocomplete="one-time-code" required pattern="[0-9]{8}" maxlength="8">
<button>Войти</button></form><p id="status" role="status"></p></main>
<script>
const statusLine=document.getElementById('status'), issue=document.getElementById('issue');
async function call(path,data){
  issue.disabled=true;
  try{
    const res=await fetch('/api/funnel/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data),redirect:'error'});
    if(res.status===401){location.reload();return}
    if(res.status===429){statusLine.textContent='Подождите минуту перед следующим запросом.';return}
    if(!res.ok)throw Error();
    if(path==='verify'){location.reload();return}
    statusLine.textContent='Проверьте личный чат с ботом SCENA.';
  }catch(e){statusLine.textContent='Не удалось подтвердить доступ. Проверьте код и подключение к Telegram.'}
  finally{issue.disabled=false}
}
issue.onclick=()=>call('issue',{});
document.querySelector('form').onsubmit=e=>{e.preventDefault();call('verify',{pin:document.getElementById('pin').value})};
</script></html>"""


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def provision(store,db):
    init(store,db)
    if not getattr(store,'operator_initialized',False):
        from . import funnel_ledger
        for sql in [AUTH_SQL,*funnel_ledger.SCHEMA]:
            db.execute(sql)
        store.operator_initialized=True


def reserve(db, now, challenge, pin_hash):
    return db.execute("""INSERT INTO funnel_operator(slot,issued,challenge,pin,remaining)
        VALUES(1,?,?,?,5) ON CONFLICT(slot) DO UPDATE SET issued=excluded.issued,
        challenge=excluded.challenge,pin=excluded.pin,remaining=5
        WHERE issued<=? RETURNING issued""",(now,challenge,pin_hash,now-60)).fetchone()


def verify(db, now, challenge, pin_hash, session):
    with transaction(db):
        row=db.execute("""UPDATE funnel_operator SET remaining=remaining-1 WHERE slot=1
            AND issued>? AND remaining>0 AND challenge=? RETURNING pin""",(now-300,challenge)).fetchone()
        if not row or not hmac.compare_digest(row[0],pin_hash):
            return False
        db.execute("""UPDATE funnel_operator SET session=?, expires=?, pin=NULL,
                   challenge=NULL, remaining=0 WHERE slot=1""",(session,now+4*3600))
        return True


def ledger(db, data, now):
    from .funnel_ledger import post
    with transaction(db):
        return post(db,data,now)


class Owner(Campaign):
    async def login(self):
        from scena_cloud_auth import COOKIE,valid_session
        self.admin=self.get_cookie(COOKIE,'')
        if not self.admin:
            return False
        from . import bootstrap
        await asyncio.to_thread(bootstrap.initialize)
        return await asyncio.to_thread(valid_session,self.admin)

    async def run(self, action):
        if not self.store.config.configured():
            raise HTTPError(503)
        def perform(db):
            provision(self.store,db)
            return action(db)
        return await asyncio.to_thread(self.store.run,perform)

    async def verified(self):
        session=self.get_cookie(OPERATOR,'')
        if not session:
            return False
        return bool(await self.run(lambda db:db.execute(
            "SELECT 1 FROM funnel_operator WHERE slot=1 AND session=? AND expires>?",
            (digest(self.admin+':'+session),time.time())).fetchone()))

    async def get(self, route=None):
        self.set_header('Content-Security-Policy',POLICY)
        if not await self.login():
            if route is None:
                return self.redirect('/auth/login?lang=ru&next=%2Fanalytics%2F')
            raise HTTPError(401)
        verified=await self.verified()
        if route is None:
            self.set_header('Content-Type','text/html; charset=utf-8')
            return self.finish((ROOT/'funnel_owner.html').read_bytes() if verified else VERIFY)
        if not verified:
            raise HTTPError(403)
        if route!='report':
            raise HTTPError(405)
        from .funnel_report import build
        start,end=self.get_query_argument('start'),self.get_query_argument('end')
        try:
            result=await self.run(lambda db:build(db,start,end,time.time()))
        except (ValueError,OverflowError):
            raise HTTPError(400) from None
        self.finish(result)

    def cookie(self,key,value,seconds):
        self.set_cookie(key,value,secure=True,httponly=True,samesite='Strict',path='/',max_age=seconds)

    def code_hash(self,nonce,pin):
        return hmac.new(self.store.config.blob.encode(),
                        f'scena-operator-v1:{self.admin}:{nonce}:{pin}'.encode(),hashlib.sha256).hexdigest()

    async def post(self,route=None):
        data=self.json_body()
        if type(data) is not dict:
            raise HTTPError(400)
        if not await self.login():
            raise HTTPError(401)
        now=time.time()
        if route=='issue':
            if not await self.telegram.ready():
                raise HTTPError(503)
            nonce=secrets.token_hex(24)
            pin=f'{secrets.randbelow(100000000):08d}'
            if not await self.run(lambda db:reserve(db,now,digest(nonce),self.code_hash(nonce,pin))):
                raise HTTPError(429)
            state,_=await self.telegram.send(f'SCENA.LIFE · Код входа в аналитику {pin}. Действует 5 минут. Никому не сообщайте код.')
            if state!='sent':
                raise HTTPError(503)
            self.cookie(CHALLENGE,nonce,300)
        elif route=='verify':
            pin=data.get('pin')
            nonce=self.get_cookie(CHALLENGE,'')
            if not nonce or not isinstance(pin,str) or len(pin)!=8 or not pin.isascii() or not pin.isdigit():
                raise HTTPError(400)
            session=secrets.token_hex(32)
            ok=await self.run(lambda db:verify(db,now,digest(nonce),self.code_hash(nonce,pin),digest(self.admin+':'+session)))
            if not ok:
                raise HTTPError(403)
            self.cookie(CHALLENGE,'',0)
            self.cookie(OPERATOR,session,14400)
        elif route=='logout':
            token=digest(self.admin+':'+self.get_cookie(OPERATOR,''))
            await self.run(lambda db:db.execute("UPDATE funnel_operator SET session=NULL, expires=0 WHERE session=?",(token,)))
            self.cookie(OPERATOR,'',0)
            self.cookie(CHALLENGE,'',0)
        elif route=='ledger':
            if not await self.verified():
                raise HTTPError(403)
            try:
                result=await self.run(lambda db:ledger(db,data,now))
            except (ValueError,TypeError,OverflowError):
                raise HTTPError(400) from None
            from .funnel_mail import wake
            wake()
            return self.finish(result)
        else:
            raise HTTPError(405)
        self.finish({'ok':True})


def owner_routes(options):
    return [(r'/analytics/?',Owner,options),
            (r'/api/funnel/(issue|verify|report|ledger|logout)',Owner,options)]

