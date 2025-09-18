# app/utils/time_utils.py

from datetime import datetime, timedelta
import pytz

BUSINESS_TZ = 'America/Sao_Paulo'

# Expediente: Segunda a Sexta, das 9h às 12h e das 13h às 19h30.
MORNING_START = (9, 0)
MORNING_END = (12, 0)
AFTERNOON_START = (13, 0)
AFTERNOON_END = (19, 30)


def _now_tz():
    tz = pytz.timezone(BUSINESS_TZ)
    return datetime.now(tz)


def is_outside_business_hours() -> bool:
    """
    Verifica se o horário atual está fora do expediente da clínica.
    Expediente: Segunda a Sexta, das 9h às 12h e das 13h às 19h30.
    """
    now = _now_tz()

    # Segunda (0) a Sexta (4)
    is_weekday = 0 <= now.weekday() <= 4
    if not is_weekday:
        return True  # É fim de semana

    # Horários de atendimento (no dia atual)
    morning_start = now.replace(hour=MORNING_START[0], minute=MORNING_START[1], second=0, microsecond=0)
    morning_end = now.replace(hour=MORNING_END[0], minute=MORNING_END[1], second=0, microsecond=0)
    afternoon_start = now.replace(hour=AFTERNOON_START[0], minute=AFTERNOON_START[1], second=0, microsecond=0)
    afternoon_end = now.replace(hour=AFTERNOON_END[0], minute=AFTERNOON_END[1], second=0, microsecond=0)

    is_in_morning_shift = morning_start <= now < morning_end
    is_in_afternoon_shift = afternoon_start <= now < afternoon_end

    return not (is_in_morning_shift or is_in_afternoon_shift)


def seconds_until_next_business_open(now: datetime | None = None) -> int:
    """Retorna, em segundos, quanto falta para o próximo início de expediente.
    Considera intervalo de almoço e fins de semana.
    """
    if now is None:
        now = _now_tz()
    tz = now.tzinfo

    # Helper para construir datetimes no mesmo dia
    def at_time(d: datetime, hh: int, mm: int) -> datetime:
        return d.replace(hour=hh, minute=mm, second=0, microsecond=0)

    weekday = now.weekday()  # 0..6

    # Dentro do expediente -> 0 segundos
    if not is_outside_business_hours():
        return 0

    today_morning_start = at_time(now, *MORNING_START)
    today_morning_end = at_time(now, *MORNING_END)
    today_afternoon_start = at_time(now, *AFTERNOON_START)
    today_afternoon_end = at_time(now, *AFTERNOON_END)

    # Antes de abrir pela manhã
    if now < today_morning_start and 0 <= weekday <= 4:
        target = today_morning_start
    # No intervalo do almoço
    elif today_morning_end <= now < today_afternoon_start and 0 <= weekday <= 4:
        target = today_afternoon_start
    else:
        # Após o expediente de hoje ou em fim de semana -> próximo dia útil 09:00
        days_ahead = 1
        next_day = now + timedelta(days=days_ahead)
        while next_day.weekday() > 4:  # pular sábado(5) e domingo(6)
            next_day = next_day + timedelta(days=1)
        target = next_day.replace(hour=MORNING_START[0], minute=MORNING_START[1], second=0, microsecond=0)

    delta = target - now
    return max(0, int(delta.total_seconds()))