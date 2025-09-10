# app/services/whisper_service.py

import requests
import logging
from openai import OpenAI
from app.config import settings

logger = logging.getLogger(__name__)
client = OpenAI(api_key=settings.OPENAI_API_KEY)


def transcribe_audio_from_url(audio_url: str) -> str:
    """
    Baixa um arquivo de áudio de uma URL e o transcreve usando OpenAI Whisper.

    Args:
        audio_url: A URL pública do arquivo de áudio.

    Returns:
        O texto transcrito.
    """
    if not audio_url:
        return ""

    logger.info(f"Baixando áudio de: {audio_url}")
    try:
        # Baixa o áudio
        response = requests.get(audio_url, timeout=20)
        response.raise_for_status()
        audio_content = response.content

        logger.info("Áudio baixado. Enviando para transcrição no Whisper...")

        # O Whisper API precisa de um objeto 'file-like', então passamos o conteúdo e um nome.
        # O nome do arquivo ajuda o Whisper a identificar o formato.
        audio_file = ("audio.ogg", audio_content)

        # Envia para a API de transcrição
        transcription = client.audio.transcriptions.create(
            model="whisper-1",
            file=audio_file
        )

        logger.info("Transcrição recebida com sucesso.")
        return transcription.text

    except requests.exceptions.RequestException as e:
        logger.error(f"Erro ao baixar o arquivo de áudio: {e}")
        return "[Erro ao processar áudio]"
    except Exception as e:
        logger.error(f"Erro ao transcrever o áudio com Whisper: {e}")
        return "[Erro ao processar áudio]"