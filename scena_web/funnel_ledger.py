"""SCENA owner ledger. Caller authenticates and wraps post() in a write transaction.

MDL amounts are integer bani. Business dates use Chişinău local time. Each confirmed
payment is one event, even if it has multiple product lines. Today's first-payer
ranking comes from (date, created, payment_id), so late entries remain correct.
"""
from calendar import monthrange
from datetime import date, datetime
from fractions import Fraction
import re
from zoneinfo import ZoneInfo

_ZONE = ZoneInfo('Europe/Chisinau')
_PRODUCTS = ('card', 'site', 'booking', 'pro', 'content')
_SOURCES = ('instagram', 'tiktok', 'youtube', 'card', 'organic', 'direct', 'other')
_UUID = re.compile('[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}')
SCHEMA = [
    """CREATE TABLE IF NOT EXISTS funnel_payments(
       payment_id TEXT PRIMARY KEY, intake_id TEXT NOT NULL, customer_id TEXT NOT NULL,
       order_id TEXT NOT NULL, date TEXT NOT NULL, amount_minor INTEGER NOT NULL CHECK(amount_minor>0),
       created REAL NOT NULL, currency TEXT NOT NULL CHECK(currency='MDL'))""",
    "CREATE INDEX IF NOT EXISTS funnel_payer ON funnel_payments(customer_id,date,created,payment_id)",
    "CREATE INDEX IF NOT EXISTS funnel_paid_request ON funnel_payments(intake_id)",
    "CREATE INDEX IF NOT EXISTS funnel_order ON funnel_payments(order_id)",
    """CREATE TABLE IF NOT EXISTS funnel_lines(
       payment_id TEXT NOT NULL, line_id TEXT NOT NULL, product_code TEXT NOT NULL,
       amount_minor INTEGER NOT NULL CHECK(amount_minor>0), subscription_id TEXT, months INTEGER,
       start_date TEXT, end_date TEXT, quantity INTEGER NOT NULL, discount_minor INTEGER NOT NULL,
       PRIMARY KEY(payment_id,line_id), FOREIGN KEY(payment_id) REFERENCES funnel_payments(payment_id))""",
    "CREATE INDEX IF NOT EXISTS funnel_agreement ON funnel_lines(subscription_id,end_date)",
    """CREATE TABLE IF NOT EXISTS funnel_refunds(
       refund_id TEXT PRIMARY KEY, payment_id TEXT NOT NULL, line_id TEXT NOT NULL, date TEXT NOT NULL,
       amount_minor INTEGER NOT NULL CHECK(amount_minor>0), created REAL NOT NULL,
       FOREIGN KEY(payment_id,line_id) REFERENCES funnel_lines(payment_id,line_id))""",
    "CREATE INDEX IF NOT EXISTS funnel_return ON funnel_refunds(payment_id,line_id,date)",
    """CREATE TABLE IF NOT EXISTS funnel_cancellations(
       subscription_id TEXT PRIMARY KEY, date TEXT NOT NULL, created REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS funnel_expenses(
       date TEXT NOT NULL, source TEXT NOT NULL, campaign TEXT NOT NULL, media INTEGER NOT NULL,
       creative INTEGER NOT NULL, sales INTEGER NOT NULL, created REAL NOT NULL,
       PRIMARY KEY(date,source,campaign))""",
]


def _require(ok):
    if not ok:
        raise ValueError('invalid_ledger_entry')


def _fields(obj, names, optional=''):
    required = set(names.split())
    _require(type(obj) is dict and required <= set(obj) <= required | set(optional.split()))


def _code(value):
    _require(isinstance(value, str) and re.fullmatch('[a-zA-Z0-9_-]{1,60}', value))
    _require(_UUID.fullmatch(value) or not re.search(r'(?:\d[-_]*){7}', value))
    return value


def _number(value, minimum=1, maximum=99_999_999_999):
    _require(type(value) is int and minimum <= value <= maximum)
    return value


def _day(ts):
    return datetime.fromtimestamp(ts, _ZONE).date().isoformat()


def _add_months(start, months):
    day = date.fromisoformat(start)
    year, month = divmod(day.month - 1 + months, 12)
    year += day.year
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1])).isoformat()


def _line(item):
    _fields(item, 'line_id product_code amount_minor', 'subscription_id months quantity discount_minor')
    product = item['product_code']
    _require(product in _PRODUCTS)
    recurring = 'subscription_id' in item
    _require(recurring == ('months' in item))
    _require(product in ('content', 'pro') if recurring else product != 'pro')
    return (_code(item['line_id']), product, _number(item['amount_minor']),
            _code(item['subscription_id']) if recurring else None,
            _number(item['months'], 1, 36) if recurring else None,
            _number(item.get('quantity', 1), 1, 10000), _number(item.get('discount_minor', 0), 0))


def _period(db, sub, months, day, customer, product):
    _require(not db.execute("SELECT 1 FROM funnel_cancellations WHERE subscription_id=?", (sub,)).fetchone())
    last = db.execute("""SELECT p.customer_id,l.product_code,p.date,l.end_date
        FROM funnel_lines l JOIN funnel_payments p USING(payment_id)
        WHERE l.subscription_id=? ORDER BY l.end_date DESC LIMIT 1""", (sub,)).fetchone()
    if last:
        _require(customer == last[0] and product == last[1] and day >= last[2])
    start = max(day, last[3]) if last else day
    return start, _add_months(start, months), 'subscription_renewed' if last else 'subscription_started'


def _payment(db, args, day, now):
    _fields(args, 'payment_id intake_id customer_id order_id lines', 'amount_minor')
    pid, intake, customer, order = (_code(args[k]) for k in ('payment_id','intake_id','customer_id','order_id'))
    _require(_UUID.fullmatch(intake))
    _require(type(args['lines']) is list and 1 <= len(args['lines']) <= 20)
    lines = [_line(item) for item in args['lines']]
    _require(len({line[0] for line in lines}) == len(lines))
    contracts = [line[3] for line in lines if line[3]]
    _require(len(set(contracts)) == len(contracts))
    total = sum(line[2] for line in lines)
    _require(total == _number(args.get('amount_minor', total)))
    old = db.execute("""SELECT intake_id,customer_id,order_id,date,amount_minor
         FROM funnel_payments WHERE payment_id=?""", (pid,)).fetchone()
    if old:
        existing = db.execute("""SELECT line_id,product_code,amount_minor,subscription_id,
            months,quantity,discount_minor FROM funnel_lines WHERE payment_id=? ORDER BY line_id""", (pid,))
        _require(tuple(old) == (intake, customer, order, day, total)
                 and list(map(tuple, existing)) == sorted(lines))
    else:
        request = db.execute("SELECT id,created,state FROM intake WHERE id=?", (intake,)).fetchone()
        _require(request and request[2] in ('sending','sent','failed','uncertain') and day >= _day(request[1]))
        _require(not db.execute("""SELECT 1 FROM funnel_payments WHERE
             (intake_id=? OR order_id=?) AND customer_id<>? LIMIT 1""", (intake, order, customer)).fetchone())
    events = []
    if not old:
        entries = []
        for lid, product, amount, sub, months, qty, discount in lines:
            start = end = None
            if sub:
                start, end, kind = _period(db, sub, months, day, customer, product)
                events.append({'name': kind, 'subscription_id': sub, 'start': start, 'end': end})
            entries.append((pid,lid,product,amount,sub,months,start,end,qty,discount))
        db.execute("""INSERT INTO funnel_payments(payment_id,intake_id,customer_id,order_id,date,
            amount_minor,created,currency) VALUES(?,?,?,?,?,?,?,'MDL')""",
                   (pid,intake,customer,order,day,total,now))
        for entry in entries:
            db.execute("""INSERT INTO funnel_lines(payment_id,line_id,product_code,amount_minor,
                subscription_id,months,start_date,end_date,quantity,discount_minor)
                VALUES(?,?,?,?,?,?,?,?,?,?)""", entry)
    first = db.execute("""SELECT payment_id FROM funnel_payments WHERE customer_id=?
        ORDER BY date,created,payment_id LIMIT 1""", (customer,)).fetchone()
    return dict(event='payment_confirmed', payment_id=pid, amount_minor=total,
                is_repeat=first[0] != pid, duplicate=bool(old), periods=events)


def _refund(db, args, day, now):
    _fields(args, 'refund_id payment_id line_id amount_minor')
    rid, pid, lid = (_code(args[k]) for k in ('refund_id', 'payment_id', 'line_id'))
    amount = _number(args['amount_minor'])
    old = db.execute("""SELECT payment_id,line_id,date,amount_minor FROM funnel_refunds
        WHERE refund_id=?""", (rid,)).fetchone()
    if old:
        _require(tuple(old) == (pid,lid,day,amount))
    else:
        line = db.execute("""SELECT p.date,l.amount_minor-COALESCE(SUM(r.amount_minor),0)
            FROM funnel_lines l JOIN funnel_payments p USING(payment_id)
            LEFT JOIN funnel_refunds r USING(payment_id,line_id)
            WHERE l.payment_id=? AND l.line_id=? GROUP BY p.date,l.amount_minor""", (pid,lid)).fetchone()
        _require(line and day >= line[0] and amount <= line[1])
        db.execute("INSERT INTO funnel_refunds VALUES(?,?,?,?,?,?)", (rid,pid,lid,day,amount,now))
    return dict(event='refund_confirmed', refund_id=rid, duplicate=bool(old))


def _cancel(db, args, day, now):
    _fields(args, 'subscription_id')
    sub = _code(args['subscription_id'])
    old = db.execute("SELECT date FROM funnel_cancellations WHERE subscription_id=?", (sub,)).fetchone()
    if old:
        _require(old[0] == day)
    else:
        last = db.execute("""SELECT p.date,l.end_date FROM funnel_lines l JOIN funnel_payments p
            USING(payment_id) WHERE subscription_id=? ORDER BY end_date DESC LIMIT 1""", (sub,)).fetchone()
        _require(last and last[0] <= day < last[1])
        db.execute("INSERT INTO funnel_cancellations VALUES(?,?,?)", (sub,day,now))
    return dict(event='subscription_cancelled', subscription_id=sub, duplicate=bool(old))


def _expense(db, args, day, now):
    _fields(args, 'source campaign media creative sales')
    source, campaign = args['source'], args['campaign']
    _require(source in _SOURCES and (campaign == '' or _code(campaign) == campaign.lower()))
    _require(not campaign.startswith('scena_qa_'))
    key = (day,source,campaign)
    values = tuple(_number(args[k], 0) for k in ('media','creative','sales'))
    old = db.execute("""SELECT media,creative,sales FROM funnel_expenses
        WHERE date=? AND source=? AND campaign=?""", key).fetchone()
    duplicate = old is not None and tuple(old) == values
    if not duplicate:
        db.execute("""INSERT INTO funnel_expenses VALUES(?,?,?,?,?,?,?)
           ON CONFLICT(date,source,campaign) DO UPDATE SET media=excluded.media,
           creative=excluded.creative,sales=excluded.sales,created=excluded.created""", (*key,*values,now))
    return dict(event='expense_recorded', duplicate=duplicate)


def post(db, body, now):
    """No client event, receipt or Telegram ack can be used as payment evidence."""
    _require(type(body) is dict)
    args = body.copy()
    _require(args.pop('confirmed', None) is True and args.pop('currency', 'MDL') == 'MDL')
    day = args.pop('date', None)
    _require(isinstance(day, str) and re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', day))
    _require(date.fromisoformat(day).isoformat() == day and day <= _day(now))
    op = args.pop('operation', None)
    actions = {'payment': _payment, 'refund': _refund, 'cancel': _cancel, 'expense': _expense}
    _require(isinstance(op, str) and op in actions)
    return {'ok': True, **actions[op](db, args, day, now)}


def mrr(db, as_of):
    """Active paid periods [start,end), after refunds through the supplied local day."""
    if isinstance(as_of, date):
        as_of = as_of.isoformat()
    totals = {'pro': Fraction(), 'content': Fraction()}
    counts = 0
    active = db.execute("""SELECT l.product_code,l.months,l.amount_minor-COALESCE(
        (SELECT SUM(r.amount_minor) FROM funnel_refunds r
         WHERE r.payment_id=l.payment_id AND r.line_id=l.line_id AND r.date<=?),0)
        FROM funnel_lines l WHERE l.subscription_id IS NOT NULL
        AND l.start_date<=? AND l.end_date>?""", (as_of,as_of,as_of))
    for product, months, net in active:
        if net > 0:
            totals[product] += Fraction(net, months)
            counts += 1
    return {'subscriptions': counts, **{name: round(value) for name, value in totals.items()}}
