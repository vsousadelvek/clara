# app/services/zapi_service.py

import requests
import logging
from app.config import settings

logger = logging.getLogger(__name__)


def _mask_secret(value: str) -> str:
    if not value:
        return "***"
    if len(value) <= 7:
        return "***"
    return value[:4] + "***" + value[-3:]


def _should_try_swap(status_code: int, text: str, json_data):
    """Determina se devemos tentar novamente com Client-Token e Client-Secret trocados."""
    msg = (text or "").lower()
    # Erros típicos de auth/config
    if status_code in (400, 401, 403):
        return True
    # Mesmo quando 200 OK, pode vir erro no corpo
    if isinstance(json_data, dict):
        err = str(json_data.get("error", "")).lower()
        if not err:
            return False
        # Palavras-chave comuns da Z-API quando credenciais estão incorretas
        if any(k in err for k in ["not allowed", "not configured", "unauthorized", "forbidden", "invalid token", "invalid client-token", "invalid client secret"]):
            return True
    # Mensagens de texto
    if any(k in msg for k in ["client-token", "not allowed", "not configured", "unauthorized", "forbidden", "invalid"]):
        return True
    return False


def send_text_message(phone: str, message: str):
    """
    Envia uma mensagem de texto para um número de telefone via Z-API.
    Usa URL completa configurada no .env que já inclui instância e token.
    """
    # URL completa da Z-API
    url = settings.ZAPI_URL

    # Garante que o número tenha prefixo "+"
    phone_normalized = phone if phone.startswith("+") else f"+{phone}"

    # Formato aceito pelo endpoint
    payload = {"phone": phone_normalized, "message": message}

    # Headers básicos + Client-Token necessário para autenticação
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Client-Token": settings.ZAPI_CLIENT_TOKEN,
    }

    # Log das informações (mascarando dados sensíveis)
    safe_url = url.replace(settings.ZAPI_CLIENT_TOKEN or "", _mask_secret(settings.ZAPI_CLIENT_TOKEN or "")) if settings.ZAPI_CLIENT_TOKEN else url

    # Headers mascarados para log
    masked_headers = {
        **headers,
        "Client-Token": _mask_secret(settings.ZAPI_CLIENT_TOKEN or ""),
    }

    logger.info(f"🚀 Enviando mensagem via Z-API")
    logger.info(f"📍 URL: {safe_url}")
    logger.info(f"🔐 Headers: {masked_headers}")
    logger.info(f"📦 Payload: {payload}")

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=20)
        logger.info(f"📊 Status: {response.status_code}")
        logger.info(f"📨 Response: {response.text}")

        if response.ok:
            try:
                data = response.json()
                if not data.get("error"):
                    logger.info(f"🎉 SUCESSO! Mensagem enviada para {phone}")
                    return data
                else:
                    logger.error(f"❌ Erro na resposta da Z-API: {data.get('error')}")
                    return None
            except ValueError:
                logger.error("❌ Resposta não é JSON válido.")
                return None
        else:
            logger.error(f"❌ Erro HTTP {response.status_code}: {response.text}")
            return None

    except requests.exceptions.RequestException as e:
        logger.error(f"❌ Erro de conexão: {e}")
        return None