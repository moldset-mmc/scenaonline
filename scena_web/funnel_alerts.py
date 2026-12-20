"""Read-only SCENA owner notices. The caller owns the durable delivery queue."""
from datetime import date, datetime
from hashlib import sha256
import re
from zoneinfo import ZoneInfo

_ZONE = ZoneInfo('Europe/Chisinau')
_JOURNAL = 'Журнал владельца · https://scena.life/analytics/'
_RESERVATIONS = 2000  # Same ceiling as Store.start, including unfinished drafts.
_DELIVERY = {
    'failed': 'Telegram отклонил уведомление о заявке.',
    'uncertain': 'Telegram не подтвердил получение уведомления.',
    'sending': 'Уже 10 минут или дольше нет подтверждения от Telegram.',
}
_LEDGER = """
    SELECT 'payment' AS kind, payment_id AS ref, date, amount_minor, created, NULL AS until_day
      FROM funnel_payments WHERE created BETWEEN ?1 AND ?2
    UNION ALL
    SELECT 'refund', refund_id, date, amount_minor, created, NULL
      FROM funnel_refunds WHERE created BETWEEN ?1 AND ?2
    UNION ALL
    SELECT 'cancel', c.subscription_id, c.date, NULL, c.created,
           (SELECT MAX(l.end_date) FROM funnel_lines l WHERE l.subscription_id=c.subscription_id)
      FROM funnel_cancellations c WHERE c.created BETWEEN ?1 AND ?2
    ORDER BY created, kind, ref"""
_INTAKE = """
    SELECT i.id, i.state, COALESCE(a.stored,i.created) AS stamp
      FROM intake i LEFT JOIN intake_attribution a ON a.intake_id=i.id
     WHERE i.state IN ('failed','uncertain','sending')
       AND COALESCE(a.stored,i.created) BETWEEN ? AND ?
       AND (i.state<>'sending' OR COALESCE(a.stored,i.created)<=?)
     ORDER BY stamp,i.id"""


def _key(kind, ref):
    # Free-form owner ledger codes must never appear in headers or messages.
    return kind + ':' + sha256((kind + '/' + ref).encode()).hexdigest()


def _money(bani):
    whole = f'{bani // 100:,}'.replace(',', ' ')
    return f'{whole},{bani % 100:02d} MDL'


def _day(day):
    return date.fromisoformat(day).strftime('%d.%m.%Y')


def _limits(resource, title, used, limit, quantity):
    if limit <= 0 or used * 100 < 80 * limit:
        return
    level = 95 if used * 100 >= 95 * limit else 80
    yield (f'capacity:{resource}:{level}', f'SCENA.LIFE · {title} · порог {level}%',
           f'{title} — занято {used * 100 // limit}% лимита. {quantity}.\n'
           'В расчёт входят и незавершённые анкеты. При исчерпании лимита '
           'приём новых заявок может остановиться. Проверьте резервы и свободный объём.\n\n' + _JOURNAL)


def alerts(db, since: float, now: float, max_bytes: int) -> list[tuple[str, str, str]]:
    """Return (dedup key, subject, text). Keep since fixed at activation.

    Only the highest current threshold is returned per resource. Keys remain
    stable across polls, including delivery state changes. Query no form data.
    """
    result = []
    for ref, state, stamp in db.execute(_INTAKE, (since, now, now - 600)):
        key = _key('delivery', ref)
        short = ref[:8] if re.fullmatch('[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}', ref) else key[-8:]
        local = datetime.fromtimestamp(stamp, _ZONE).strftime('%d.%m.%Y %H:%M')
        result.append((key, 'SCENA.LIFE · Проверьте доставку заявки',
                       f'Заявка {short}… сохранена. {_DELIVERY[state]}\n'
                       f'Время по Кишинёву — {local}. Откройте журнал и проверьте заявку. '
                       'Повторная отправка анкеты не требуется.\n\n' + _JOURNAL))
    for kind, ref, day, amount, created, end in db.execute(_LEDGER, (since, now)):
        key = _key(kind, ref)
        if kind == 'cancel':
            title = 'Отменено продление подписки'
            detail = f'Оплаченный период завершается {_day(end)}.' if end else 'Проверьте оплаченный период.'
        else:
            title = 'Подтверждена оплата' if kind == 'payment' else 'Подтверждён возврат'
            detail = f'Сумма по журналу владельца — {_money(amount)}.'
        local = datetime.fromtimestamp(created, _ZONE).strftime('%d.%m.%Y %H:%M')
        result.append((key, 'SCENA.LIFE · ' + title,
                       f'{title}. {detail}\nДата операции — {_day(day)}. '
                       f'Запись внесена {local} по Кишинёву.\n\n' + _JOURNAL))
    count, size = db.execute('SELECT count(*), COALESCE(sum(reserved_bytes),0) FROM intake').fetchone()
    result.extend(_limits('reservations', 'Резервы анкет', count, _RESERVATIONS,
                          f'Использовано {count} из {_RESERVATIONS}'))
    result.extend(_limits('photos', 'Объём для фотографий', size, max_bytes,
                          f'Зарезервировано {size} из {max_bytes} байт'))
    return result
