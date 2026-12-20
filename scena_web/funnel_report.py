"""Private SCENA pilot. Read only, never open intake answers or client contacts.

The cash book uses local transaction dates. Funnel stages use the first-entry
cohort with a separate 30-day observation window. A Telegram delivery is never
used as evidence of payment.
"""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .funnel_ledger import mrr

ZONE = ZoneInfo('Europe/Chisinau')
WINDOW = 30 * 86400
PATH = ('card_started', 'card_created', 'result_viewed', 'offer_viewed')
KEYS = ('visitors', 'examples', 'starts', 'cards', 'results', 'offers',
        'leads', 'delivered', 'payers', 'gaps')


def _day(ts):
    return datetime.fromtimestamp(ts, ZONE).date().isoformat()


def _midnight(day):
    return datetime.combine(day, time.min, ZONE).timestamp()


def _rows(db, sql, args=()):
    return (dict(r) for r in db.execute(sql, args))


def _pages(db, sql, args):
    # Bound individual response sizes from the remote libSQL service. Both
    # scans have a deterministic order and a common received-at cut-off.
    offset = 0
    while True:
        part = db.execute(sql + ' LIMIT 4096 OFFSET ?', (*args, offset)).fetchall()
        yield from map(dict, part)
        if len(part) < 4096:
            break
        offset += len(part)


def _inputs(db, now):
    # Only the non-identifying fields needed for reconciliation. A draft is
    # excluded even when analytics arrived ahead of the last photo upload.
    sql = """SELECT i.id intake_id, i.created, i.state, a.visitor_id, a.card_id,
             a.source, a.last_source, a.locale, a.route, a.product product_code,
             a.campaign, a.medium, a.content, a.stored, a.delivered
             FROM intake i LEFT JOIN intake_attribution a ON a.intake_id=i.id
             WHERE i.state<>'uploading' AND i.created<=? ORDER BY i.created DESC,i.id"""
    leads = {r['intake_id']: r for r in _rows(db, sql, (now,))}
    payment_rows = """SELECT payment_id, customer_id, intake_id, order_id, date, created
                      FROM funnel_payments WHERE created<=? ORDER BY date,created,payment_id"""
    payments, first, linked = {}, {}, defaultdict(set)
    for p in _rows(db, payment_rows, (now,)):
        payments[p['payment_id']] = p
        p['lines'] = []
        p['is_repeat'] = p['customer_id'] in first
        first.setdefault(p['customer_id'], p)
        lead = leads.get(p['intake_id'])
        if lead:
            lead.setdefault('customer_id', p['customer_id'])
            if lead['visitor_id'] and lead['stored'] is not None:
                linked[lead['visitor_id']].add(p['customer_id'])

    # Merge browsers only where verified orders identify one unambiguous customer.
    identities = {v: 'customer:' + next(iter(ids)) for v, ids in linked.items() if len(ids) == 1}
    return leads, payments, first, identities


def _journeys(db, since, until, now, identities, leads):
    # Never count a repeat visit in a later campaign as a new acquisition.
    # Earlier linked visits are needed when a customer used another device.
    sql = """SELECT e.visitor_id,e.at,e.route,e.locale,e.source,e.campaign,e.medium,e.content
        FROM funnel_events e
        WHERE e.name='landing_view' AND e.at<? AND e.received<=?
          AND (e.at>=? OR e.visitor_id IN (SELECT visitor_id FROM intake_attribution WHERE stored IS NOT NULL))
          AND e.at=(SELECT min(b.at) FROM funnel_events b
                    WHERE b.visitor_id=e.visitor_id AND b.name='landing_view' AND b.received<=?)
        ORDER BY e.at,e.rowid"""
    entrants = {}
    for row in _pages(db, sql, (until, now, since, now)):
        v = row['visitor_id']
        entrants.setdefault(identities.get(v, v), row)
    # The language of the submitted form can differ from the language of
    # the first visit. Use the latter for the acquisition revenue breakdown.
    for lead in leads.values():
        v = lead['visitor_id']
        first = entrants.get(identities.get(v, v))
        if first and lead['stored'] is not None and first['at'] <= lead['stored']:
            lead['first_touch'] = {k: first[k] for k in ('source','locale','campaign','medium','content')}
    cohort = {k: v for k, v in entrants.items() if v['at'] >= since}
    for entry in cohort.values():
        entry.update(cards={}, example=None, started=None, long=None, leads=[], payers=set(), linked=set())
    if not cohort:
        return cohort
    sql = """SELECT visitor_id,card_id,name,at,route FROM funnel_events
             WHERE at>=? AND at<? AND received<=?
             AND name IN ('landing_view','example_view','card_started','card_created','result_viewed','offer_viewed')
             ORDER BY at,received,rowid"""
    for row in _pages(db, sql, (since, until + WINDOW, now)):
        visitor, stamp, name = row['visitor_id'], row['at'], row['name']
        entry = cohort.get(identities.get(visitor, visitor))
        if not entry or not entry['at'] <= stamp < entry['at'] + WINDOW:
            continue
        if row['route'] == 'newcard':
            if name == 'landing_view' and entry['long'] is None:
                entry['long'] = stamp
            continue
        if name == 'example_view' and entry['started'] is None:
            entry['example'] = stamp
        if name == 'card_started' and entry['started'] is None:
            entry['started'] = stamp
        if name in PATH:
            path = entry['cards'].setdefault(row['card_id'], [])
            if len(path) < len(PATH) and PATH[len(path)] == name:
                path.append(stamp)
    return cohort


def _within(p, end):
    # Manual bank entries record a date, not a fabricated time of day. On the
    # cut-off date only a receipt entered before the deadline is unambiguous.
    if p['created'] < end or p['date'] < _day(end):
        return True
    if p['date'] == _day(end) and _midnight(date.fromisoformat(p['date'])) < end:
        return None
    return False


def _trace(cohort, leads, first, identities, now):
    for lead in leads.values():
        v = lead['visitor_id']
        entry = cohort.get(identities.get(v, v))
        stored = lead['stored']
        if not entry or stored is None or stored > now or not entry['at'] <= stored < entry['at'] + WINDOW:
            continue
        # Server evidence may be complete even when a visitor omitted a middle
        # step. Keep those sales in acquisition counts, out of the ordered path.
        path = entry['cards'].get(lead['card_id'], ())
        if lead.get('last_source'):
            entry.setdefault('last_source', lead['last_source'])
        if lead['route'] == 'newcard':
            valid = entry['long'] is not None and entry['long'] <= stored
        else:
            valid = len(path) == len(PATH) and path[-1] <= stored
        if valid:
            entry['leads'].append(lead)
        else:
            entry['gap'] = True
    ambiguous = 0
    for customer, p in first.items():
        lead = leads.get(p['intake_id'])
        if not lead or lead['stored'] is None or lead['stored'] > p['created']:
            continue
        v = lead['visitor_id']
        entry = cohort.get(identities.get(v, v))
        if not entry or not entry['at'] <= lead['stored'] < entry['at'] + WINDOW:
            continue
        within = _within(p, entry['at'] + WINDOW)
        if within is None:
            ambiguous += 1
        if within:
            entry['linked'].add(customer)
            entry['last_source'] = lead['last_source'] or 'unknown'
            if lead in entry['leads']:
                entry['payers'].add(customer)
    return ambiguous


def _count(rows):
    counts = dict.fromkeys(KEYS, 0)
    for entry in rows:
        progress = max(map(len, entry['cards'].values()), default=0)
        counts['visitors'] += 1
        counts['examples'] += entry['example'] is not None
        for i, k in enumerate(('starts','cards','results','offers')):
            counts[k] += progress > i
        counts['leads'] += bool(entry['leads'])
        counts['delivered'] += any(l['delivered'] is not None and l['state']=='sent' and
                                   l['delivered'] < entry['at']+WINDOW for l in entry['leads'])
        counts['payers'] += bool(entry['payers'])
        counts['gaps'] += bool(entry.get('gap'))
    if not counts['visitors']:
        counts = dict.fromkeys(KEYS)
    counts['registered'] = None
    return counts


def _split(cohort, fields):
    groups = defaultdict(list)
    for entry in cohort.values():
        groups[tuple(entry[k] for k in fields)].append(entry)
    return groups


def _route(e):
    if e['route'] == 'newcard':
        return 'newcard'
    if e['example'] is not None:
        return 'example'
    return 'guest_skip' if e['started'] is not None else 'undecided'


def _finance(db, leads, payments, first, start, end, now):
    cash = []
    sums = defaultdict(lambda: dict(gross=0, refunds=0, units=0))
    new = repeats = renewals = unknown = 0
    seen = set()
    # Refunds follow original product and source, even across report months.
    refunds = defaultdict(lambda: [0, 0])
    for r in _rows(db, 'SELECT payment_id,line_id,date,amount_minor FROM funnel_refunds WHERE created<=?', (now,)):
        values = refunds[r['payment_id'],r['line_id']]
        values[0] += r['amount_minor']
        if start <= r['date'] <= end:
            values[1] += r['amount_minor']
    sql = """SELECT payment_id,line_id,product_code,amount_minor,quantity,
             subscription_id,start_date,end_date,months FROM funnel_lines ORDER BY payment_id,line_id"""
    for line in _rows(db, sql):
        pid = line.pop('payment_id')
        if pid in payments:
            payments[pid]['lines'].append(line)
    for pid, p in payments.items():
        current = start <= p['date'] <= end
        intake = leads.get(p['intake_id'])
        original = leads.get(first[p['customer_id']]['intake_id'])
        source = original.get('first_touch', original) if original and original['stored'] is not None else {}
        last = intake if intake and intake['stored'] is not None else {}
        if current:
            new += not p['is_repeat']
            repeats += p['is_repeat']
            unknown += not source or source.get('source') == 'unknown'
        for line in p['lines']:
            sid = line['subscription_id']
            if sid:
                renewals += current and sid in seen
                seen.add(sid)
            line['refunded_minor'], refunded = refunds[pid,line['line_id']]
            if current or refunded:
                amount = line['amount_minor'] if current else 0
                product = sums[line['product_code']]
                product['gross'] += amount
                product['refunds'] += refunded
                product['units'] += line['quantity'] if current else 0
                cash.append(dict(source=source.get('source') or 'unknown',
                                 locale=source.get('locale') or 'unknown',
                                 campaign=source.get('campaign') or '',
                                 medium=source.get('medium') or '',
                                 content=source.get('content') or '',
                                 last_source=last.get('last_source') or 'unknown',
                                 net=amount-refunded))
    products = [dict(product_code=k, **v, net=v['gross']-v['refunds']) for k,v in sorted(sums.items())]
    gross = sum(v['gross'] for v in products)
    refunded = sum(v['refunds'] for v in products)
    active = mrr(db, min(end, _day(now))) if payments else {}
    totals = dict(gross=gross if cash else None, refunds=refunded if cash else None,
                  net=gross-refunded if cash else None, new_payers=new if cash else None,
                  repeat_payments=repeats if cash else None, renewals=renewals if cash else None,
                  pro_mrr=active.get('pro'), content_mrr=active.get('content'),
                  subscriptions=active.get('subscriptions'), unlinked_payments=unknown)
    return totals, cash, products


def _cost(visits, spend, closed):
    count = sum(len(e['linked']) for e in visits)
    cost = sum(r['media']+r['creative']+r['sales'] for r in spend) if spend else None
    media = sum(r['media'] for r in spend) if spend else None
    # A spend row for one campaign cannot stand for another. Explicit zeros
    # are valid. Absent rows and unclosed windows never imply free acquisition.
    coverage = {(s['source'],s['campaign']) for s in spend}
    complete = all((v['source'],v['campaign']) in coverage for v in visits)
    valid = closed and count and complete and cost is not None
    return dict(expenses=cost, cac=round(cost/count) if valid else None,
                media_cac=round(media/count) if valid else None,
                cohort_payers=count if visits else None)


def _summary(cohort, cash, fields, expenses, closed):
    groups = _split(cohort, fields)
    result = []
    amounts, spend = defaultdict(int), defaultdict(list)
    for row in cash:
        amounts[tuple(row[k] for k in fields)] += row['net']
    for row in expenses:
        spend[tuple(row[k] for k in fields)].append(row)
    for key in sorted(set(groups) | set(amounts) | set(spend)):
        entries = groups[key]
        stats = _count(entries)
        metrics = _cost(entries, spend[key], closed)
        stats.update(metrics, net=amounts.get(key), ordered_payers=stats['payers'],
                     payers=metrics['cohort_payers'])
        result.append(dict(zip(fields,key), **stats))
    return result


def build(db, start, end, now):
    """Return aggregate metrics and recent coded records, not personal answers."""
    try:
        a, b = date.fromisoformat(start), date.fromisoformat(end)
        if not (a.isoformat()==start and b.isoformat()==end and 0 <= (b-a).days < 366
                and 2000 <= a.year and b.year < 2100):
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError('invalid_dates') from None
    since, until = _midnight(a), _midnight(b + timedelta(days=1))
    closed = until + WINDOW <= now
    leads, payments, first, identities = _inputs(db, now)
    cohort = _journeys(db, since, until, now, identities, leads)
    unclear = _trace(cohort, leads, first, identities, now)
    counts = _count(cohort.values())
    totals, cash, products = _finance(db, leads, payments, first, start, end, now)
    expenses = list(_rows(db, """SELECT date,source,campaign,media,creative,sales FROM funnel_expenses
        WHERE date BETWEEN ? AND ? AND created<=? ORDER BY date DESC,source,campaign""", (start,end,now)))
    totals.update(_cost(cohort.values(), expenses, closed))
    totals.update(unknown_window=unclear, gaps=counts['gaps'],
                  unattributed=sum(1 for l in leads.values()
                                   if l['stored'] is None and since <= l['created'] < until))
    for entry in cohort.values():
        entry['journey'] = _route(entry)
    routes = [dict(route=key[0], **_count(group)) for key,group in sorted(_split(cohort, ('journey',)).items())]
    matrix = [dict(source=key[0], locale=key[1], **_count(group))
              for key,group in sorted(_split(cohort, ('source','locale')).items())]
    recent = [dict(intake_id=r['intake_id'],date=_day(r['created']),state=r['state'],
                   product_code=r['product_code'],source=r['source'] or 'unknown',
                   locale=r['locale'] or 'unknown', customer_id=r.get('customer_id'))
              for r in list(leads.values())[:100]]
    latest = [dict((k,v) for k,v in p.items() if k!='created')
              for p in sorted(payments.values(),key=lambda p:p['created'],reverse=True)[:100]]
    last = []
    for e in cohort.values():
        e.setdefault('last_source', e['source'])
    for row in _summary(cohort, cash, ('last_source',), [], closed):
        row['source'] = row.pop('last_source')
        last.append(row)
    return dict(start=start, end=end, closed=closed, totals=totals, funnel=counts,
                routes=routes, matrix=matrix, products=products, expenses=expenses,
                sources=_summary(cohort,cash,('source',),expenses,closed),
                languages=_summary(cohort,cash,('locale',),[],closed),
                campaigns=_summary(cohort,cash,('source','campaign'),expenses,closed),
                creatives=_summary(cohort,cash,('source','medium','campaign','content','locale'),[],closed),
                last_touch=last, intakes=recent, payments=latest)
