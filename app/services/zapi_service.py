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


import time

def _send_single_message(phone: str, message: str):
    """
    Envia uma única mensagem de texto para um número de telefone via Z-API.
    Função interna que envia apenas uma mensagem.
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

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=20)

        if response.ok:
            try:
                data = response.json()
                if not data.get("error"):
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