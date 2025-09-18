# app/bot/tasks.py
import logging
import json
import time
from datetime import datetime
from typing import List, Optional, Dict
from app.celery_app import celery
import redis
from redis.exceptions import ConnectionError, TimeoutError, ResponseError
from celery.exceptions import Retry

# Importa o schema do novo arquivo, quebrando a dependência circular
from app.schemas import ZApiWebhookPayload
from app.bot.logic import get_ai_response, save_conversation_history
from app.config import settings
from app.services import zapi_service
from app.database import get_db, Lead
from app.utils.time_utils import is_outside_business_hours, seconds_until_next_business_open

logger = logging.getLogger(__name__)

# Cliente Redis para gerenciar o debounce com configurações de retry
redis_client = redis.Redis.from_url(
    settings.REDIS_URL, 
    decode_responses=True,
    socket_connect_timeout=30,
    socket_timeout=30,
    socket_keepalive=True,
    socket_keepalive_options={
        1: 1,  # TCP_KEEPIDLE
        2: 3,  # TCP_KEEPINTVL
        3: 5,  # TCP_KEEPCNT
    },
    retry_on_timeout=True,
    retry_on_error=[ConnectionError, TimeoutError, ResponseError],
    health_check_interval=30
)

def safe_redis_operation(operation, *args, **kwargs):
    """Wrapper para operações Redis com tratamento de erro e retry."""
    max_retries = 3
    retry_delay = 5

    for attempt in range(max_retries):
        try:
            return operation(*args, **kwargs)
        except (ConnectionError, TimeoutError, ResponseError) as e:
            logger.warning(f"Erro Redis (tentativa {attempt + 1}/{max_retries}): {e}")
            if attempt == max_retries - 1:
                logger.error(f"Falha final na operação Redis após {max_retries} tentativas: {e}")
                raise
            time.sleep(retry_delay * (2 ** attempt))  # Backoff exponencial
        except Exception as e:
            logger.error(f"Erro inesperado na operação Redis: {e}")
            raise

    return None

DEBOUNCE_SECONDS = 20
DEBOUNCE_KEY_PREFIX = "debounce_messages:"

# Follow-up (Lembretes) - configuração e chaves
FOLLOW_UPS = [
    ("30min", 30 * 60, "Ainda está por aí? Alguma dúvida sobre o que conversamos?"),
    ("6h", 6 * 60 * 60, "Oi! Conseguiu ver as informações que passei?"),
    ("24h", 24 * 60 * 60, "Oi! Conversamos ontem e não obtive seu retorno. Ficou alguma dúvida ou precisa de mais esclarecimentos?")
]
FOLLOWUP_KEY_PREFIX = "followups:agendados:"
LAST_USER_TS_PREFIX = "followups:ultimo_msg_usuario:"
SENT_FOLLOWUP_KEY_PREFIX = "followups:sent:"

def _is_lead_qualified(phone: str) -> bool:
    """Verifica no banco se o lead está qualificado/convetido para evitar follow-ups."""
    db = next(get_db())
    try:
        lead = db.query(Lead).filter(Lead.phone == phone).first()
        if not lead:
            return False
        return (lead.status or "").upper() in ("QUALIFICADO", "CONVERTIDO")
    except Exception as e:
        logger.error(f"[FOLLOW-UP] Erro ao verificar qualificação do lead {phone}: {e}")
        return False
    finally:
        db.close()

def cancel_follow_ups_for_phone(phone: str, motivo: str = ""):
    """Cancela todos os follow-ups agendados para um telefone."""
    try:
        key = f"{FOLLOWUP_KEY_PREFIX}{phone}"
        data = safe_redis_operation(redis_client.get, key)
        if not data:
            logger.info(f"[FOLLOW-UP] Nenhum follow-up agendado para {phone} a cancelar.")
            return
        try:
            agendados: Dict[str, Dict[str, str]] = json.loads(data)
        except Exception:
            agendados = {}
        cancelados = 0
        for label, info in agendados.items():
            task_id = info.get("task_id")
            if task_id:
                try:
                    celery.control.revoke(task_id, terminate=True)
                    cancelados += 1
                except Exception as revoke_error:
                    logger.warning(f"[FOLLOW-UP] Erro ao revogar task {task_id}: {revoke_error}")
        safe_redis_operation(redis_client.delete, key)
        if cancelados:
            logger.info(f"[FOLLOW-UP] {cancelados} follow-up(s) cancelado(s) para {phone}. Motivo: {motivo}")
        else:
            logger.info(f"[FOLLOW-UP] Não havia tasks válidas para cancelar para {phone}.")
    except Exception as e:
        logger.error(f"[FOLLOW-UP] Erro ao cancelar follow-ups de {phone}: {e}", exc_info=True)

def schedule_follow_ups_for_phone(phone: str):
    """Agenda os 3 follow-ups para o telefone, se não qualificado.
    Evita duplicidades: se já houver follow-ups pendentes para o número, não agenda novamente.
    """
    try:
        if _is_lead_qualified(phone):
            logger.info(f"[FOLLOW-UP] Lead {phone} já qualificado/convetido. Não irá agendar follow-ups.")
            # Garantir que não há pendências antigas
            cancel_follow_ups_for_phone(phone, motivo="Lead qualificado")
            return

        # Se já houverem follow-ups pendentes registrados, não reagendar para evitar duplicidade
        key = f"{FOLLOWUP_KEY_PREFIX}{phone}"
        existing = redis_client.get(key)
        if existing:
            try:
                data = json.loads(existing)
                if data:
                    logger.info(f"[FOLLOW-UP] Já existem follow-ups pendentes para {phone}. Não será reagendado.")
                    return
            except Exception:
                # Se registro estiver corrompido, apaga e segue com novo agendamento
                redis_client.delete(key)

        agendados: Dict[str, Dict[str, str]] = {}
        agora = int(time.time())
        for label, delay, mensagem in FOLLOW_UPS:
            scheduled_at = agora
            result = send_follow_up_task.apply_async(args=[phone, label, scheduled_at, mensagem], countdown=delay)
            agendados[label] = {"task_id": result.id, "scheduled_at": str(scheduled_at), "delay": str(delay)}
            logger.info(f"[FOLLOW-UP] Agendado '{label}' para {phone} em {delay}s. Task={result.id}")
        redis_client.set(key, json.dumps(agendados))
    except Exception as e:
        logger.error(f"[FOLLOW-UP] Erro ao agendar follow-ups para {phone}: {e}", exc_info=True)

def _remover_followup_registro(phone: str, label: str):
    """Remove um follow-up específico do registro Redis após envio/cancelamento."""
    try:
        key = f"{FOLLOWUP_KEY_PREFIX}{phone}"
        data = redis_client.get(key)
        if not data:
            return
        agendados = json.loads(data)
        agendados.pop(label, None)
        if agendados:
            redis_client.set(key, json.dumps(agendados))
        else:
            redis_client.delete(key)
    except Exception:
        pass

@celery.task(name="send_follow_up_task")
def send_follow_up_task(phone: str, label: str, scheduled_at: int, mensagem: str):
    """Task que envia um follow-up específico se as condições forem atendidas.
    Regras extras:
    - Nunca enviar fora do horário comercial; reagendar para a próxima abertura.
    - Garantir idempotência: cada label é enviada no máximo 1x por telefone.
    """
    try:
        # Segurança: não enviar se lead estiver qualificado
        if _is_lead_qualified(phone):
            logger.info(f"[FOLLOW-UP] Ignorado '{label}' para {phone}: lead qualificado/convertido.")
            _remover_followup_registro(phone, label)
            return

        # Checar se houve mensagem do usuário após o agendamento
        last_ts = redis_client.get(f"{LAST_USER_TS_PREFIX}{phone}")
        if last_ts and int(last_ts) > int(scheduled_at):
            logger.info(f"[FOLLOW-UP] Ignorado '{label}' para {phone}: usuário interagiu depois do agendamento.")
            _remover_followup_registro(phone, label)
            return

        # Checar idempotência (já foi enviado?)
        sent_key = f"{SENT_FOLLOWUP_KEY_PREFIX}{phone}:{label}"
        if redis_client.get(sent_key):
            logger.info(f"[FOLLOW-UP] '{label}' para {phone} já foi enviado anteriormente. Abortando duplicidade.")
            _remover_followup_registro(phone, label)
            return

        # Fora do horário comercial? reagendar para a próxima abertura
        if is_outside_business_hours():
            seconds = seconds_until_next_business_open()
            if seconds > 0:
                logger.info(f"[FOLLOW-UP] Fora do expediente. Reagendando '{label}' para {phone} em {seconds}s (próxima abertura).")
                result = send_follow_up_task.apply_async(args=[phone, label, scheduled_at, mensagem], countdown=seconds)
                # Atualiza registro no Redis com o novo task_id
                try:
                    key = f"{FOLLOWUP_KEY_PREFIX}{phone}"
                    data = redis_client.get(key)
                    agendados = json.loads(data) if data else {}
                    agendados[label] = {"task_id": result.id, "scheduled_at": str(scheduled_at), "delay": str(seconds)}
                    redis_client.set(key, json.dumps(agendados))
                except Exception as e:
                    logger.warning(f"[FOLLOW-UP] Falha ao atualizar registro de reagendamento para {phone}/{label}: {e}")
                return

        # Tenta marcar como enviado (SETNX); se não conseguir, outra task venceu a corrida
        set_ok = redis_client.set(name=sent_key, value="1", nx=True, ex=60 * 60 * 48)
        if not set_ok:
            logger.info(f"[FOLLOW-UP] Outro worker já enviou '{label}' para {phone}. Abortando duplicidade.")
            _remover_followup_registro(phone, label)
            return

        logger.info(f"[FOLLOW-UP] Enviando '{label}' para {phone}.")
        zapi_service.send_text_message(phone, mensagem)
    except Exception as e:
        logger.error(f"[FOLLOW-UP] Erro ao enviar '{label}' para {phone}: {e}", exc_info=True)
    finally:
        _remover_followup_registro(phone, label)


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

        # Registrar última interação do usuário e cancelar follow-ups pendentes
        try:
            redis_client.set(f"{LAST_USER_TS_PREFIX}{phone}", str(int(time.time())))
            cancel_follow_ups_for_phone(phone, motivo="Nova mensagem do usuário")
        except Exception as e:
            logger.warning(f"[FOLLOW-UP] Falha ao atualizar interação/cancelar para {phone}: {e}")

        # Criar um payload unificado combinando todas as mensagens
        unified_payload = create_unified_payload(messages_list)

        if unified_payload:
            logger.info(f"[DEBOUNCE] Iniciando processamento unificado para {phone}")
            response_text, text_from_user = get_ai_response(unified_payload)
            save_conversation_history(phone, text_from_user, response_text)
            logger.info(f"[DEBOUNCE] Processamento para {phone} concluído.")

            # Agendar follow-ups inteligentes (se aplicável)
            schedule_follow_ups_for_phone(phone)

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