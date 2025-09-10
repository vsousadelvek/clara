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
)