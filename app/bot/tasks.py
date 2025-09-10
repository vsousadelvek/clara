# app/bot/tasks.py
import logging
import json
from typing import List
from app.celery_app import celery
import redis

# Importa o schema do novo arquivo, quebrando a dependência circular
from app.schemas import ZApiWebhookPayload
from app.bot.logic import get_ai_response, save_conversation_history
from app.config import settings

logger = logging.getLogger(__name__)

# Cliente Redis para gerenciar o debounce
redis_client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)

DEBOUNCE_SECONDS = 20
DEBOUNCE_KEY_PREFIX = "debounce_messages:"


@celery.task(name="accumulate_and_process_message_task")
def accumulate_and_process_message_task(payload_dict: dict):
    """
    Tarefa que acumula mensagens por usuário e agenda o processamento com debounce.
    """
    try:
        logger.info(f"[DEBOUNCE] Recebido payload para acumulação: {payload_dict}")

        payload = ZApiWebhookPayload.parse_obj(payload_dict)
        phone = payload.phone

        logger.info(f"[DEBOUNCE] Processando mensagem do tipo '{payload.message_type}' para {phone}")

        # Verificar se deve ignorar a mensagem
        if payload.fromMe:
            logger.info(f"[DEBOUNCE] Mensagem enviada por nós mesmos, ignorando: {phone}")
            return

        ignored_types = ['DeliveredCallback', 'ReadCallback', 'ConnectedCallback', 'DisconnectedCallback']
        if payload.message_type in ignored_types:
            logger.info(f"[DEBOUNCE] Tipo de callback ignorado: {payload.message_type} para {phone}")
            return

        debounce_key = f"{DEBOUNCE_KEY_PREFIX}{phone}"

        # Adicionar mensagem ao buffer do usuário
        messages_data = redis_client.get(debounce_key)
        if messages_data:
            messages_list = json.loads(messages_data)
            logger.info(f"[DEBOUNCE] Buffer existente encontrado com {len(messages_list)} mensagem(s)")
        else:
            messages_list = []
            logger.info(f"[DEBOUNCE] Criando novo buffer para {phone}")

        messages_list.append(payload_dict)
        logger.info(f"[DEBOUNCE] Buffer agora tem {len(messages_list)} mensagem(s)")

        # Salvar de volta no Redis com TTL
        redis_client.setex(debounce_key, DEBOUNCE_SECONDS + 5, json.dumps(messages_list))

        # Cancelar task anterior se existir
        task_id_key = f"{debounce_key}:task_id"
        previous_task_id = redis_client.get(task_id_key)
        if previous_task_id:
            celery.control.revoke(previous_task_id, terminate=True)
            logger.info(f"[DEBOUNCE] Cancelada task anterior {previous_task_id} para {phone}")

        # Agendar nova task de processamento
        task_result = process_accumulated_messages_task.apply_async(
            args=[phone], 
            countdown=DEBOUNCE_SECONDS
        )

        # Salvar ID da nova task
        redis_client.setex(task_id_key, DEBOUNCE_SECONDS + 5, task_result.id)

        logger.info(f"[DEBOUNCE] Mensagem de {phone} adicionada ao buffer. Task {task_result.id} agendada para {DEBOUNCE_SECONDS}s")

    except Exception as e:
        logger.error(f"[DEBOUNCE ERROR] Falha ao acumular mensagem: {e}", exc_info=True)


@celery.task(name="process_accumulated_messages_task")
def process_accumulated_messages_task(phone: str):
    """
    Processa todas as mensagens acumuladas para um usuário após o período de debounce.
    """
    try:
        debounce_key = f"{DEBOUNCE_KEY_PREFIX}{phone}"
        messages_data = redis_client.get(debounce_key)

        if not messages_data:
            logger.info(f"[DEBOUNCE] Nenhuma mensagem encontrada para {phone}")
            return

        messages_list = json.loads(messages_data)

        if not messages_list:
            logger.info(f"[DEBOUNCE] Lista de mensagens vazia para {phone}")
            return

        logger.info(f"[DEBOUNCE] Processando {len(messages_list)} mensagem(s) acumulada(s) para {phone}")

        # Criar um payload unificado combinando todas as mensagens
        unified_payload = create_unified_payload(messages_list)

        if unified_payload:
            logger.info(f"[DEBOUNCE] Iniciando processamento unificado para {phone}")
            response_text, text_from_user = get_ai_response(unified_payload)
            save_conversation_history(phone, text_from_user, response_text)
            logger.info(f"[DEBOUNCE] Processamento para {phone} concluído.")

        # Limpar dados do Redis
        redis_client.delete(debounce_key)
        redis_client.delete(f"{debounce_key}:task_id")

    except Exception as e:
        logger.error(f"[DEBOUNCE ERROR] Falha ao processar mensagens acumuladas para {phone}: {e}", exc_info=True)


def create_unified_payload(messages_list: List[dict]) -> ZApiWebhookPayload:
    """
    Cria um payload unificado a partir de uma lista de mensagens fragmentadas.
    """
    if not messages_list:
        return None

    # Usar a primeira mensagem como base
    base_payload = messages_list[0].copy()

    # Coletar todos os textos das mensagens
    unified_texts = []
    file_urls = []
    captions = []

    logger.info(f"[DEBOUNCE] Analisando {len(messages_list)} mensagem(s) para unificação")

    for i, msg_dict in enumerate(messages_list):
        try:
            logger.info(f"[DEBOUNCE] Mensagem {i+1}: {msg_dict}")

            # Extrair texto baseado no tipo de mensagem
            text_content = ""

            # Verificar diferentes formas de texto
            if 'text' in msg_dict and msg_dict['text'] and isinstance(msg_dict['text'], dict):
                if 'message' in msg_dict['text'] and msg_dict['text']['message']:
                    text_content = msg_dict['text']['message']
            elif 'message' in msg_dict and msg_dict['message']:
                text_content = msg_dict['message']

            if text_content:
                unified_texts.append(text_content)
                logger.info(f"[DEBOUNCE] Texto extraído da mensagem {i+1}: {text_content}")

            # Coletar URLs de arquivos - verificar múltiplas formas
            file_url = None

            logger.info(f"[DEBOUNCE] Verificando URLs na mensagem {i+1}...")

            # Forma padrão
            if 'fileUrl' in msg_dict and msg_dict['fileUrl']:
                file_url = msg_dict['fileUrl']
                logger.info(f"[DEBOUNCE] Encontrado fileUrl: {file_url}")
            # Alternativas
            elif 'file_url' in msg_dict and msg_dict['file_url']:
                file_url = msg_dict['file_url']
                logger.info(f"[DEBOUNCE] Encontrado file_url: {file_url}")
            elif 'audio' in msg_dict and msg_dict['audio'] and isinstance(msg_dict['audio'], dict):
                logger.info(f"[DEBOUNCE] Campo audio encontrado: {msg_dict['audio']}")
                if 'audioUrl' in msg_dict['audio']:
                    file_url = msg_dict['audio']['audioUrl']
                    logger.info(f"[DEBOUNCE] Encontrado audioUrl: {file_url}")
                elif 'url' in msg_dict['audio']:
                    file_url = msg_dict['audio']['url']
                    logger.info(f"[DEBOUNCE] Encontrado audio.url: {file_url}")
                elif 'fileUrl' in msg_dict['audio']:
                    file_url = msg_dict['audio']['fileUrl']
                    logger.info(f"[DEBOUNCE] Encontrado audio.fileUrl: {file_url}")
            elif 'image' in msg_dict and msg_dict['image'] and isinstance(msg_dict['image'], dict):
                logger.info(f"[DEBOUNCE] Campo image encontrado: {msg_dict['image']}")
                if 'imageUrl' in msg_dict['image']:
                    file_url = msg_dict['image']['imageUrl']
                elif 'url' in msg_dict['image']:
                    file_url = msg_dict['image']['url']
                elif 'fileUrl' in msg_dict['image']:
                    file_url = msg_dict['image']['fileUrl']
            elif 'document' in msg_dict and msg_dict['document'] and isinstance(msg_dict['document'], dict):
                logger.info(f"[DEBOUNCE] Campo document encontrado: {msg_dict['document']}")
                if 'documentUrl' in msg_dict['document']:
                    file_url = msg_dict['document']['documentUrl']
                elif 'url' in msg_dict['document']:
                    file_url = msg_dict['document']['url']
                elif 'fileUrl' in msg_dict['document']:
                    file_url = msg_dict['document']['fileUrl']
            else:
                logger.info(f"[DEBOUNCE] Nenhum campo de arquivo encontrado na mensagem {i+1}")

            if file_url:
                file_urls.append(file_url)
                logger.info(f"[DEBOUNCE] URL de arquivo extraído da mensagem {i+1}: {file_url}")
            else:
                logger.info(f"[DEBOUNCE] Nenhuma URL de arquivo encontrada na mensagem {i+1}")

            # Coletar legendas
            if 'caption' in msg_dict and msg_dict['caption']:
                captions.append(msg_dict['caption'])
                logger.info(f"[DEBOUNCE] Legenda extraída da mensagem {i+1}: {msg_dict['caption']}")

        except Exception as e:
            logger.warning(f"[DEBOUNCE] Erro ao processar mensagem individual {i+1}: {e}")
            continue

    # Criar payload unificado
    unified_text = " ".join(unified_texts) if unified_texts else ""

    # Atualizar o base_payload com os dados unificados
    if unified_texts:
        if len(unified_texts) > 1:
            logger.info(f"[DEBOUNCE] Unificando {len(unified_texts)} mensagens de texto: {unified_text}")

        base_payload['message'] = unified_text
        if 'text' not in base_payload or not base_payload['text']:
            base_payload['text'] = {}
        if isinstance(base_payload['text'], dict):
            base_payload['text']['message'] = unified_text

    # Se há arquivos, usar o primeiro encontrado
    if file_urls:
        base_payload['fileUrl'] = file_urls[0]
        logger.info(f"[DEBOUNCE] Usando arquivo: {file_urls[0]}")

        # Se não tinha texto mas tem arquivo, garantir que o tipo seja apropriado
        if not unified_text:
            if any(ext in file_urls[0].lower() for ext in ['.mp3', '.ogg', '.wav', '.m4a', '.aac']):
                base_payload['type'] = 'audio'
            elif any(ext in file_urls[0].lower() for ext in ['.jpg', '.jpeg', '.png', '.gif', '.webp']):
                base_payload['type'] = 'image'
            else:
                base_payload['type'] = 'document'

    if captions:
        base_payload['caption'] = " ".join(captions)
        logger.info(f"[DEBOUNCE] Legendas unificadas: {base_payload['caption']}")

    logger.info(f"[DEBOUNCE] Payload final unificado: {base_payload}")

    try:
        return ZApiWebhookPayload.parse_obj(base_payload)
    except Exception as e:
        logger.error(f"[DEBOUNCE] Erro ao criar payload unificado: {e}")
        return None


@celery.task(name="process_message_task")
def process_message_task(payload_dict: dict):
    """
    Tarefa Celery que executa todo o processamento de uma mensagem em background.
    (Mantida para compatibilidade, mas não é mais usada diretamente)
    """
    try:
        # Usa o schema para validar e estruturar o dicionário recebido
        payload = ZApiWebhookPayload.parse_obj(payload_dict)
        phone = payload.phone

        logger.info(f"[TASK] Iniciando processamento para {phone}")

        response_text, text_from_user = get_ai_response(payload)

        save_conversation_history(phone, text_from_user, response_text)

        logger.info(f"[TASK] Processamento para {phone} concluído.")

    except Exception as e:
        logger.error(f"[TASK ERROR] Falha ao processar a mensagem para {payload_dict.get('phone')}: {e}", exc_info=True)