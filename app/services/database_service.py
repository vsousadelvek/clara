# app/services/database_service.py

import logging
from datetime import datetime
from sqlalchemy.orm import Session
from app.database import get_db, Lead, Conversation
from app.config import settings
from langchain_openai import ChatOpenAI

logger = logging.getLogger(__name__)

def find_or_create_lead(phone: str, name: str = None) -> tuple[Lead, bool]:
    """
    Busca um lead pelo telefone ou cria um novo.
    Retorna (lead, is_new) onde is_new indica se foi criado agora.
    """
    db = next(get_db())
    try:
        # Buscar lead existente
        lead = db.query(Lead).filter(Lead.phone == phone).first()

        if lead:
            # Atualizar último contato
            lead.last_contact = datetime.now()
            if name and not lead.name:
                lead.name = name
            db.commit()
            db.refresh(lead)
            logger.info(f"Lead existente encontrado: {phone}")
            return lead, False
        else:
            # Criar novo lead
            new_lead = Lead(
                phone=phone,
                name=name,
                status="NOVO"
            )
            db.add(new_lead)
            db.commit()
            db.refresh(new_lead)
            logger.info(f"Novo lead criado: {phone}")
            return new_lead, True

    except Exception as e:
        logger.error(f"Erro ao buscar/criar lead {phone}: {e}")
        db.rollback()
        # Em caso de erro, retorna como novo lead para não quebrar o fluxo
        return Lead(phone=phone, name=name, status="NOVO"), True
    finally:
        db.close()

def set_lead_name(phone: str, name: str) -> bool:
    """
    Atualiza o nome do lead identificado pelo telefone.
    Retorna True em caso de sucesso.
    """
    if not name:
        return False
    db = next(get_db())
    try:
        lead = db.query(Lead).filter(Lead.phone == phone).first()
        if not lead:
            # criar lead se não existir
            lead = Lead(phone=phone, name=name, status="NOVO")
            db.add(lead)
        else:
            lead.name = name
            lead.last_contact = datetime.now()
        db.commit()
        return True
    except Exception as e:
        logger.error(f"Erro ao atualizar nome do lead {phone}: {e}")
        db.rollback()
        return False
    finally:
        db.close()

def save_conversation(phone: str, user_message: str, bot_response: str):
    """
    Salva uma conversa no banco de dados.
    """
    db = next(get_db())
    try:
        # Buscar ou criar lead
        lead, _ = find_or_create_lead(phone)

        # Salvar mensagem do usuário
        if user_message:
            user_conv = Conversation(
                lead_id=lead.id,
                message=user_message,
                is_from_user=True
            )
            db.add(user_conv)

        # Salvar resposta do bot
        if bot_response:
            bot_conv = Conversation(
                lead_id=lead.id,
                message=bot_response,
                is_from_user=False
            )
            db.add(bot_conv)

        db.commit()
        logger.info(f"Conversa salva para {phone}")

        # Atualizar resumo do lead se necessário
        update_lead_summary(lead.id, db)

    except Exception as e:
        logger.error(f"Erro ao salvar conversa para {phone}: {e}")
        db.rollback()
    finally:
        db.close()

def update_lead_summary(lead_id: int, db: Session = None):
    """
    Atualiza automaticamente o resumo do lead com base nas conversas usando IA.
    """
    should_close_db = db is None
    if db is None:
        db = next(get_db())

    try:
        lead = db.query(Lead).filter(Lead.id == lead_id).first()
        if not lead:
            return

        # Buscar últimas conversas do usuário
        user_messages = db.query(Conversation).filter(
            Conversation.lead_id == lead_id,
            Conversation.is_from_user == True
        ).order_by(Conversation.timestamp.desc()).limit(10).all()

        if not user_messages:
            return

        # Criar prompt para resumir
        messages_text = "\n".join([msg.message for msg in reversed(user_messages)])

        llm = ChatOpenAI(
            model="gpt-4o-mini",
            api_key=settings.OPENAI_API_KEY,
            temperature=0
        )

        prompt = f"""
        Analise as mensagens do cliente e crie um resumo conciso (máximo 200 caracteres) sobre:
        1. O que o cliente quer/precisa
        2. Tipo de interesse (Dermatológica, Estética, Cirúrgica)

        Mensagens do cliente:
        {messages_text}

        Responda apenas o resumo direto, sem explicações:
        """

        summary = llm.invoke(prompt).content.strip()

        # Identificar tipo de interesse
        interest_type = "Dermatológica"  # padrão
        if any(word in summary.lower() for word in ["estética", "estético", "beleza", "rejuvenescimento"]):
            interest_type = "Estética"
        elif any(word in summary.lower() for word in ["cirurgia", "cirúrgica", "operação"]):
            interest_type = "Cirúrgica"

        # Atualizar lead
        lead.summary = summary[:200]  # Limitar caracteres
        lead.interest_type = interest_type
        lead.status = "QUALIFICADO" if len(user_messages) >= 3 else "NOVO"

        db.commit()
        logger.info(f"Resumo atualizado para lead {lead_id}: {summary}")

    except Exception as e:
        logger.error(f"Erro ao atualizar resumo do lead {lead_id}: {e}")
        if db:
            db.rollback()
    finally:
        if should_close_db and db:
            db.close()

def get_all_leads(limit: int = 100):
    """
    Retorna todos os leads com suas informações básicas.
    """
    db = next(get_db())
    try:
        leads = db.query(Lead).order_by(Lead.last_contact.desc()).limit(limit).all()
        return leads
    except Exception as e:
        logger.error(f"Erro ao buscar leads: {e}")
        return []
    finally:
        db.close()

def get_lead_conversations(lead_id: int):
    """
    Retorna todas as conversas de um lead específico.
    """
    db = next(get_db())
    try:
        conversations = db.query(Conversation).filter(
            Conversation.lead_id == lead_id
        ).order_by(Conversation.timestamp.asc()).all()
        return conversations
    except Exception as e:
        logger.error(f"Erro ao buscar conversas do lead {lead_id}: {e}")
        return []
    finally:
        db.close()
