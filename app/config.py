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

settings = Settings()