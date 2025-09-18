# app/celery_app.py
from celery import Celery
from app.config import settings

# Cria a instância do Celery
# O 'broker' é o Redis, que o Celery usa para receber as tarefas.
celery = Celery(
    "clara_worker",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL, # Backend para armazenar resultados (opcional)
    include=["app.bot.tasks"] # Lista de módulos onde as tarefas estão definidas
)

celery.conf.update(
    task_track_started=True,
    # Configurações de resilência para conexões Redis
    broker_connection_retry=True,
    broker_connection_retry_on_startup=True,
    broker_connection_max_retries=10,
    broker_connection_retry_delay=5,
    broker_heartbeat=30,
    broker_transport_options={
        'retry_on_timeout': True,
        'retry_on_error': True,
        'socket_keepalive': True,
        'socket_keepalive_options': {
            1: 1,  # TCP_KEEPIDLE
            2: 3,  # TCP_KEEPINTVL  
            3: 5,  # TCP_KEEPCNT
        },
        'health_check_interval': 30,
        'socket_timeout': 30.0,
        'socket_connect_timeout': 30.0,
    },
    # Configurações do resultado backend
    result_backend_transport_options={
        'retry_on_timeout': True,
        'retry_on_error': True,
        'socket_keepalive': True,
        'socket_keepalive_options': {
            1: 1,  # TCP_KEEPIDLE
            2: 3,  # TCP_KEEPINTVL
            3: 5,  # TCP_KEEPCNT
        },
        'health_check_interval': 30,
        'socket_timeout': 30.0,
        'socket_connect_timeout': 30.0,
    },
    # Configurações de retry para tasks
    task_retry_max=3,
    task_retry_delay=60,
    task_default_retry_delay=60,
    task_reject_on_worker_lost=True,
    # Worker configurations
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    worker_max_tasks_per_child=1000,
    # Timeout configurations
    task_soft_time_limit=300,  # 5 minutos
    task_time_limit=600,       # 10 minutos
)