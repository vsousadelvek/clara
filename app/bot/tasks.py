# app/bot/tasks.py
import logging
from app.celery_app import celery

# Importa o schema do novo arquivo, quebrando a dependência circular
from app.schemas import ZApiWebhookPayload
from app.bot.logic import get_ai_response, save_conversation_history

logger = logging.getLogger(__name__)


@celery.task(name="process_message_task")
def process_message_task(payload_dict: dict):
    """
    Tarefa Celery que executa todo o processamento de uma mensagem em background.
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