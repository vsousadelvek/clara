# app/config.py

import os
from dotenv import load_dotenv

load_dotenv()

class Settings:
    # OpenAI
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

    # Z-API
    # URL completa da Z-API (já inclui instância, token e endpoint)
    ZAPI_URL = os.getenv("ZAPI_URL")

    # Mantido para compatibilidade (pode ser removido futuramente se não usado em outros lugares)
    ZAPI_INSTANCE_ID = os.getenv("ZAPI_INSTANCE_ID")
    ZAPI_CLIENT_TOKEN = os.getenv("ZAPI_CLIENT_TOKEN")
    ZAPI_CLIENT_SECRET = os.getenv("ZAPI_CLIENT_SECRET")
    # Controla se devemos tentar o endpoint REST (/message/send-message-text) antes do token-style
    ZAPI_USE_REST = os.getenv("ZAPI_USE_REST", "false").lower() == "true"

    # PostgreSQL Database
    POSTGRES_HOST = os.getenv("POSTGRES_HOST", "postgres_db")
    POSTGRES_PORT = int(os.getenv("POSTGRES_PORT", 5432))
    POSTGRES_DB = os.getenv("POSTGRES_DB", "clara_db")
    POSTGRES_USER = os.getenv("POSTGRES_USER", "clara_user")
    POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "clara_pass123")

    DATABASE_URL = f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_HOST}:{POSTGRES_PORT}/{POSTGRES_DB}"

    # Redis
    REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
    REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
    REDIS_URL = f"redis://{REDIS_HOST}:{REDIS_PORT}"

    # Debounce
    DEBOUNCE_SECONDS = int(os.getenv("DEBOUNCE_SECONDS", 20))

    # Intervalo entre mensagens fragmentadas
    MESSAGE_INTERVAL_SECONDS = float(os.getenv("MESSAGE_INTERVAL_SECONDS", 1.5))

    # Delay após enviar status "digitando" antes da mensagem (segundos)
    TYPING_DELAY_SECONDS = float(os.getenv("TYPING_DELAY_SECONDS", 2.0))

    # Habilitar/desabilitar o status "digitando" (True/False)
    ENABLE_TYPING_INDICATOR = os.getenv("ENABLE_TYPING_INDICATOR", "true").lower() == "true"

settings = Settings()