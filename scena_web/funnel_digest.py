"""Owner email. Local calendar activity and 30-day cohorts have separate clocks."""
from datetime import date, timedelta
import re

from . import funnel_report as report

DAY = timedelta(days=1)
CHANNELS = {'instagram': 'Instagram', 'tiktok': 'TikTok', 'youtube': 'YouTube',
            'organic': 'Органика', 'card': 'Из визиток', 'direct': 'Прямые',
            'other': 'Другие', 'unknown': 'Без источника'}
LANG = {'ru': 'RU', 'ro': 'RO', 'en': 'EN', 'unknown': 'Без языка'}
# Tags are supplied by a visitor. Never echo arbitrary strings or personal
# names in email, even if they would be valid slugs in the owner dashboard.
CLIP = re.compile(r'(?:ru|ro|en)_(?:[a-z][0-9]{1,4}|bio)')


def _cash(n):
    if n is None:
        return '—'
    sign = '−' if n < 0 else ''
    whole, bani = divmod(abs(n), 100)
    return sign + f'{whole:,}'.replace(',', ' ') + f',{bani:02d}'


def _date(d):
    return d.strftime('%d.%m.%Y')


def _activity(db, d, now):
    """Count daily events, without inferring timestamps for omitted steps."""
    lo, hi = report._midnight(d), report._midnight(d + DAY)
    hi = min(hi, now)
    stats = dict(db.execute("""
        SELECT COUNT(DISTINCT CASE WHEN name='landing_view' THEN session_id END) visits,
               COUNT(DISTINCT CASE WHEN name='landing_view' THEN visitor_id END) visitors,
               COUNT(DISTINCT CASE WHEN name='card_created' THEN card_id END) cards,
               COUNT(CASE WHEN name='html_exported' THEN 1 END) exports
          FROM funnel_events WHERE at>=? AND at<? AND received<=?""", (lo, hi, now)).fetchone())
    stats.update(dict(db.execute("""
        SELECT COUNT(*) leads,
               COUNT(CASE WHEN i.state='sent' AND (i.message_id>0 OR a.delivered IS NOT NULL)
                          THEN 1 END) delivered,
               COUNT(CASE WHEN a.stored IS NULL THEN 1 END) unattributed
        FROM intake i LEFT JOIN intake_attribution a ON i.id=a.intake_id
        WHERE i.state<>'uploading' AND COALESCE(a.stored,i.created)>=?
          AND COALESCE(a.stored,i.created)<? AND i.created<=?""", (lo, hi, now)).fetchone()))
    day = d.isoformat()
    stats.update(dict(db.execute("""
        SELECT COUNT(*) payments, SUM(amount_minor) gross,
               (SELECT SUM(amount_minor) FROM funnel_refunds WHERE date=? AND created<=?) refunds,
               (SELECT SUM(media+creative+sales) FROM funnel_expenses WHERE date=? AND created<=?) spend
        FROM funnel_payments WHERE date=? AND created<=?""", (day, now) * 3).fetchone()))
    stats['net'] = ((stats['gross'] or 0) - (stats['refunds'] or 0)
                    if stats['gross'] is not None or stats['refunds'] is not None else None)
    return stats


def _split(rows, key, names, required):
    found = {r[key]: r for r in rows}
    for code, title in names.items():
        if code not in required and code not in found:
            continue
        r = found.get(code, {})
        suffix = f" · расходы {_cash(r['expenses'])} MDL" if r.get('expenses') is not None else ''
        yield (f"{title} · {r.get('visitors') or 0} → {r.get('leads') or 0} → "
               f"{r.get('payers') or 0} · {_cash(r.get('net'))} MDL{suffix}")


def _clips(data):
    # Sum per code within each channel, without emailing arbitrary campaign names.
    clips = {}
    for row in data:
        src, code = row['source'], row['content']
        if src not in CHANNELS or not CLIP.fullmatch(code):
            continue
        key = (CHANNELS[src], code)
        x = clips.setdefault(key, [0, 0, 0, None])
        for i, field in enumerate(('visitors', 'leads', 'payers', 'net')):
            if row[field] is not None:
                x[i] = (x[i] or 0) + row[field]
    rows = sorted(clips.items(), key=lambda item: (-item[1][0], item[0]))
    for (source, code), (visits, leads, payers, net) in rows[:9]:
        yield f'{source} · {code} · {visits} → {leads} → {payers} · {_cash(net)} MDL'
    if not rows:
        yield 'Нет данных по кодам роликов.'
    if len(rows) > 9:
        yield f'Другие коды в кабинете — {len(rows)-9}.'


def _closed(db, d, now):
    # Calendar days can have 23/25 hours. Use the same exact closing cut-off
    # as the dashboard, including on the day after clocks change.
    end = min(d, date.fromisoformat(report._day(now - report.WINDOW)) - DAY)
    lo, hi = report._midnight(end), report._midnight(end + DAY)
    if not db.execute("""SELECT 1 FROM funnel_events WHERE name='landing_view'
                         AND at>=? AND at<? AND received<=? LIMIT 1""", (lo, hi, now)).fetchone():
        return f'Стоимость привлечения (CAC) · нет входов за {_date(end)} в аналитике.'
    cohort = report.build(db, end.isoformat(), end.isoformat(), now)
    totals = cohort['totals']
    if not cohort['closed'] or totals['cohort_payers'] is None:
        return f'Стоимость привлечения (CAC) · нет полной группы за {_date(end)}.'
    if totals['unknown_window']:
        return f'CAC за {_date(end)} · уточните дату и время пограничных оплат.'
    if not totals['cohort_payers']:
        return f'CAC за {_date(end)} · нет подтверждённых первых оплат за 30 суток.'
    if totals['cac'] is None:
        return f'CAC за {_date(end)} · не хватает расходов по кампаниям.'
    return (f"Первый вход {_date(end)} · новых плательщиков за 30 суток — {totals['cohort_payers']}. "
            f"Стоимость привлечения (CAC) — {_cash(totals['cac'])} MDL.")


def build_digest(db, day: str, now: float, *, intraday=False) -> tuple[str, str]:
    """Compose a daily report using the same first-touch rules as /analytics/."""
    d = date.fromisoformat(day)
    if intraday:
        if day != '2026-12-20' or day != report._day(now):
            raise ValueError('snapshot date mismatch')
    elif day != d.isoformat() or report._midnight(d + DAY) > now:
        raise ValueError('closed calendar day required')
    a, b = _activity(db, d, now), _activity(db, d - DAY, now)
    data = report.build(db, day, day, now)
    totals, f = data['totals'], data['funnel']
    missing = a['leads'] - a['delivered']
    subject = (f"SCENA.LIFE · {_date(d)} · заявки {a['leads']} · оплаты {a['payments']}"
               + (f" · доставка не подтверждена {missing}" if missing else ""))
    lines = [
        f"SCENA.LIFE · {_date(d)} · Кишинёв",
        f"Визиты {a['visits']} · визитки {a['cards']} · заявки {a['leads']} · оплаты {a['payments']}",
        (f"Telegram · доставлено {a['delivered']} из {a['leads']}. Без подтверждения — {missing}."
         if a['leads'] else "Telegram · новых заявок за сутки нет."),
        '', f"За сутки · в скобках {_date(d - DAY)}",
        f"Визиты с согласием {a['visits']} ({b['visits']}) · браузеры {a['visitors']} ({b['visitors']})",
        f"Визитки {a['cards']} ({b['cards']}) · экспорты HTML {a['exports']} ({b['exports']})",
        f"Заявки {a['leads']} ({b['leads']}) · оплаты {a['payments']} ({b['payments']})",
        f"Поступления {_cash(a['gross'])} ({_cash(b['gross'])}) MDL",
        f"Возвраты {_cash(a['refunds'])} ({_cash(b['refunds'])}) MDL",
        f"После возвратов {_cash(a['net'])} ({_cash(b['net'])}) MDL",
        f"Внесённые расходы {_cash(a['spend'])} ({_cash(b['spend'])}) MDL",
        'Прочерк означает отсутствие записей. Деньги учитываются по дате операции в журнале.',
    ]
    if a['unattributed'] or b['unattributed']:
        lines.append(f"Заявки без аналитики {a['unattributed']} ({b['unattributed']}) учтены по дате создания.")
    lines.extend(['', f"Первый вход {_date(d)} · предварительные данные"])
    if f['visitors']:
        conversion = f"{f['payers'] / f['visitors']:.1%}".replace('.', ',')
        lines.append(f"Весь путь до оплаты прошли {f['payers']} из {f['visitors']} ({conversion}).")
    else:
        lines.append('Новых посетителей в аналитике нет. Конверсию пока не рассчитать.')
    lines.extend([
        'Новые посетители → дошли до заявки по всем этапам → новые плательщики.',
        'Первые оплаты учтены и при пропуске промежуточных шагов.',
        'Суммы за сутки после возвратов включают повторные покупки. Итоги групп не складывайте.',
        *_split(data['sources'], 'source', CHANNELS, ('instagram', 'tiktok', 'youtube')),
        '', *_split(data['languages'], 'locale', LANG, ('ru', 'ro', 'en')),
        '', 'Ролики и ссылки в профиле · до 9 по числу новых посетителей',
        *_clips(data['creatives']),
        '', 'Стоимость привлечения рассчитывается после 30 суток при полном учёте расходов.',
        _closed(db, d, now),
        '', 'Что проверить',
    ])
    prompts = []
    if missing:
        prompts.append('Откройте журнал и проверьте доставку заявок в Telegram перед повторной отправкой.')
    if totals['unlinked_payments'] or f['gaps']:
        prompts.append('Сверьте привязку платежей к заявкам и пропуски этапов.')
    if any(r['visitors'] and r['expenses'] is None for r in data['campaigns']):
        prompts.append('Внесите расходы по каждой кампании. Для бесплатного размещения подтвердите нулевые затраты, если их не было.')
    if not a['visits']:
        prompts.append('Нет зафиксированных входов. Если реклама шла, проверьте метки и переходы в рекламном кабинете.')
    if not prompts:
        prompts.append('Сверьте журнал оплат и возвратов с выпиской.')
    lines.extend('• ' + p for p in prompts)
    lines.extend(['', 'Кабинет владельца · https://scena.life/analytics/'])
    return subject, '\n'.join(lines)
