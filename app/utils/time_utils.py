# app/utils/time_utils.py

from datetime import datetime
import pytz


def is_outside_business_hours() -> bool:
    """
    Verifica se o horário atual está fora do expediente da clínica.
    Expediente: Segunda a Sexta, das 9h às 12h e das 13h às 19h30.
    """
    # Fuso horário de São Paulo como referência para o Brasil
    tz = pytz.timezone('America/Sao_Paulo')
    now = datetime.now(tz)

    # Segunda (0) a Sexta (4)
    is_weekday = 0 <= now.weekday() <= 4

    if not is_weekday:
        return True  # É fim de semana

    # Horários de atendimento
    morning_start = now.replace(hour=9, minute=0, second=0, microsecond=0)
    morning_end = now.replace(hour=12, minute=0, second=0, microsecond=0)
    afternoon_start = now.replace(hour=13, minute=0, second=0, microsecond=0)
    afternoon_end = now.replace(hour=19, minute=30, second=0, microsecond=0)

    is_in_morning_shift = morning_start <= now < morning_end
    is_in_afternoon_shift = afternoon_start <= now < afternoon_end

    if is_in_morning_shift or is_in_afternoon_shift:
        return False  # Está dentro do expediente

    return True  # Está fora do expediente