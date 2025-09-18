# app/services/zapi_service.py

import requests
import logging
import time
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




def _send_single_message(phone: str, message: str):
    """
    Envia uma única mensagem de texto para um número de telefone via Z-API.
    Tenta primeiro o endpoint REST /message/send-message-text (que garante o efeito
    "digitando" via delayTyping) e, em caso de falha, faz fallback para o endpoint
    token-style configurado em ZAPI_URL (geralmente /instances/{id}/token/{token}/send-text).
    """
    # Normaliza número (E.164 com +)
    phone_normalized = phone if phone.startswith("+") else f"+{phone}"

    # Obter delay de digitação em segundos (range 1-15 conforme documentação Z-API)
    typing_seconds = 0
    try:
        typing_config = float(getattr(settings, "TYPING_DELAY_SECONDS", 0) or 0)
        if typing_config > 0:
            # Garantir que esteja no range válido de 1-15 segundos
            typing_seconds = max(1, min(15, int(typing_config)))
    except Exception:
        typing_seconds = 0

    # Payload comum aos estilos de endpoint
    payload = {"phone": phone_normalized, "message": message}
    if getattr(settings, "ENABLE_TYPING_INDICATOR", False) and typing_seconds > 0:
        payload["delayTyping"] = typing_seconds

    # Monta URLs e headers de cada tentativa
    token_url = settings.ZAPI_URL
    # Deriva a raiz do host a partir da token_url (padrão https://api.z-api.io)
    try:
        from urllib.parse import urlsplit
        parts = urlsplit(token_url)
        base_api_root = f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else "https://api.z-api.io"
    except Exception:
        base_api_root = "https://api.z-api.io"

    rest_url = f"{base_api_root}/message/send-message-text"

    attempts = []

    # 1) Tenta REST se habilitado e se tivermos credenciais adequadas
    if getattr(settings, "ZAPI_USE_REST", False) and getattr(settings, "ZAPI_INSTANCE_ID", None) and getattr(settings, "ZAPI_CLIENT_TOKEN", None):
        rest_headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Instance-Id": settings.ZAPI_INSTANCE_ID,
            "Client-Token": settings.ZAPI_CLIENT_TOKEN,
        }
        if getattr(settings, "ZAPI_CLIENT_SECRET", None):
            rest_headers["Client-Secret"] = settings.ZAPI_CLIENT_SECRET
        attempts.append(("REST", rest_url, rest_headers))

    # 2) Fallback: token-style URL da configuração
    token_headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if getattr(settings, "ZAPI_CLIENT_TOKEN", None):
        token_headers["Client-Token"] = settings.ZAPI_CLIENT_TOKEN
    attempts.append(("TOKEN", token_url, token_headers))

    last_error = None

    for style, url, headers in attempts:
        # Log seguro do payload e endpoint (mascarando segredos)
        masked_headers = {k: (v if k not in ["Client-Token", "Client-Secret"] else _mask_secret(v)) for k, v in headers.items()}
        try:
            delay_typing_value = payload.get('delayTyping', 0)
            delay_display = f"{delay_typing_value}s" if delay_typing_value > 0 else "disabled"
            logger.info(f"📤 Enviando via {style}: {url} | delayTyping={delay_display} | phone={phone_normalized}")
            logger.debug(f"Headers: {masked_headers}")

            # Log completo da requisição para debug
            logger.info(f"🔍 REQUISIÇÃO COMPLETA Z-API:")
            logger.info(f"   URL: {url}")
            logger.info(f"   Method: POST")
            logger.info(f"   Headers: {masked_headers}")
            logger.info(f"   Payload completo: {payload}")

            resp = requests.post(url, headers=headers, json=payload, timeout=20)

            # Log da resposta
            logger.info(f"📥 RESPOSTA Z-API:")
            logger.info(f"   Status Code: {resp.status_code}")
            logger.info(f"   Response: {resp.text[:500]}...")

            if resp.ok:
                try:
                    data = resp.json()
                except ValueError:
                    logger.error("❌ Resposta não é JSON válido.")
                    last_error = "invalid_json"
                    continue

                if not isinstance(data, dict) or data.get("error"):
                    logger.error(f"❌ Erro na resposta da Z-API ({style}): {data}")
                    last_error = data
                    # Se falhou no REST, tentar fallback
                    continue

                # Sucesso
                return data
            else:
                logger.error(f"❌ Erro HTTP {resp.status_code} ({style}): {resp.text}")
                last_error = f"HTTP {resp.status_code}"
                # tenta próximo
                continue
        except requests.exceptions.RequestException as e:
            logger.error(f"❌ Erro de conexão ({style}) para {url}: {e}")
            last_error = str(e)
            continue

    # Se todas as tentativas falharem
    logger.error(f"❌ Falha ao enviar mensagem após todas as tentativas. Último erro: {last_error}")
    return None


def send_text_message(phone: str, message: str):
    """
    Envia uma mensagem de texto fragmentada por parágrafo para um número de telefone via Z-API.
    Cada parágrafo é enviado como uma mensagem separada com intervalo entre elas.
    """
    if not message or not message.strip():
        logger.warning("Mensagem vazia, nada para enviar.")
        return None

    # Log das informações (mascarando dados sensíveis)
    safe_url = settings.ZAPI_URL.replace(settings.ZAPI_CLIENT_TOKEN or "", _mask_secret(settings.ZAPI_CLIENT_TOKEN or "")) if settings.ZAPI_CLIENT_TOKEN else settings.ZAPI_URL

    # Headers mascarados para log
    masked_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Client-Token": _mask_secret(settings.ZAPI_CLIENT_TOKEN or ""),
    }

    logger.info(f"🚀 Enviando mensagem fragmentada via Z-API")
    logger.info(f"📍 URL: {safe_url}")
    logger.info(f"🔐 Headers: {masked_headers}")

    # Fragmentar a mensagem por parágrafos
    paragraphs = _split_message_by_paragraphs(message)

    logger.info(f"📦 Mensagem dividida em {len(paragraphs)} parágrafo(s)")

    results = []

    for i, paragraph in enumerate(paragraphs, 1):
        if not paragraph.strip():  # Pular parágrafos vazios
            continue

        # O indicador 'digitando...' é controlado automaticamente pela Z-API via parâmetro delayTyping
        logger.info(f"📨 Enviando parágrafo {i}/{len(paragraphs)}: {paragraph[:50]}...")

        result = _send_single_message(phone, paragraph)

        if result:
            logger.info(f"🎉 Parágrafo {i} enviado com sucesso para {phone}")
            results.append(result)
        else:
            logger.error(f"❌ Falha ao enviar parágrafo {i} para {phone}")

        # Intervalo entre mensagens para não sobrecarregar a API
        if i < len(paragraphs):
            time.sleep(settings.MESSAGE_INTERVAL_SECONDS)

    if results:
        logger.info(f"🎉 SUCESSO! {len(results)} parágrafo(s) enviado(s) para {phone}")
        return results[0]  # Retorna o resultado da primeira mensagem para compatibilidade
    else:
        logger.error(f"❌ Falha ao enviar mensagens para {phone}")
        return None


def _split_message_by_paragraphs(message: str) -> list[str]:
    """
    Divide uma mensagem em fragmentos menores para humanizar o envio.
    Prioriza frases naturais e parágrafos curtos.
    """
    if not message:
        return []

    # Primeiro, dividir por quebras de linha duplas (parágrafos reais)
    paragraphs = message.split('\n\n')

    # Se não há quebras duplas, dividir por quebras simples
    if len(paragraphs) == 1:
        paragraphs = message.split('\n')

    # Processar cada parágrafo individualmente
    final_fragments = []

    for paragraph in paragraphs:
        cleaned = paragraph.strip()
        if not cleaned:
            continue

        # Se o parágrafo é curto, manter como está
        if len(cleaned) <= 150:
            final_fragments.append(cleaned)
        else:
            # Dividir parágrafos longos em frases
            fragments = _split_long_paragraph(cleaned, max_length=150)
            final_fragments.extend(fragments)

    return final_fragments


def _split_long_paragraph(text: str, max_length: int = 150) -> list[str]:
    """
    Divide um parágrafo longo em fragmentos menores baseado em pontuação natural.
    Prioriza quebras em pontos, vírgulas e outras pausas naturais.
    """
    if len(text) <= max_length:
        return [text]

    # Tentar dividir por diferentes pontuações em ordem de prioridade
    separators = ['. ', '? ', '! ', '; ', ', ', ' - ', ' — ']

    best_split = None
    for separator in separators:
        if separator in text:
            parts = text.split(separator)
            if len(parts) > 1:
                best_split = (parts, separator)
                break

    # Se não encontrou separadores, forçar divisão por espaços
    if not best_split:
        words = text.split(' ')
        chunks = []
        current_chunk = ""

        for word in words:
            test_chunk = current_chunk + (" " if current_chunk else "") + word
            if len(test_chunk) <= max_length:
                current_chunk = test_chunk
            else:
                if current_chunk:
                    chunks.append(current_chunk.strip())
                current_chunk = word

        if current_chunk:
            chunks.append(current_chunk.strip())

        return chunks

    # Reconstruir as partes com o separador correto
    parts, separator = best_split
    chunks = []
    current_chunk = ""

    for i, part in enumerate(parts):
        # Adicionar o separador de volta (exceto para o último)
        if i < len(parts) - 1:
            part_with_sep = part + separator.rstrip()
        else:
            part_with_sep = part

        test_chunk = current_chunk + (" " if current_chunk else "") + part_with_sep

        if len(test_chunk) <= max_length:
            current_chunk = test_chunk
        else:
            # Se o chunk atual não está vazio, salvá-lo
            if current_chunk:
                chunks.append(current_chunk.strip())
                current_chunk = part_with_sep
            else:
                # Se uma única parte é muito longa, dividir recursivamente
                if len(part_with_sep) > max_length:
                    sub_chunks = _split_long_paragraph(part_with_sep, max_length)
                    chunks.extend(sub_chunks)
                    current_chunk = ""
                else:
                    current_chunk = part_with_sep

    # Adicionar o último chunk se não estiver vazio
    if current_chunk:
        chunks.append(current_chunk.strip())

    return chunks