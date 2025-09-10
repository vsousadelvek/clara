# app/bot/memory.py

from langchain_redis.chat_message_history import RedisChatMessageHistory
from app.config import settings


def get_conversation_memory(session_id: str):
    """
    Cria e retorna um objeto de memória de conversa para uma sessão específica,
    usando o Redis como backend.

    Args:
        session_id: Identificador único da sessão (usaremos o número de telefone).
    """
    return RedisChatMessageHistory(session_id=session_id, redis_url=settings.REDIS_URL)