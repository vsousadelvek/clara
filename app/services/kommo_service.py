# app/services/kommo_service.py

import requests
import logging
from app.config import settings

logger = logging.getLogger(__name__)


def find_patient_by_phone(phone: str) -> bool:
    """
    Busca um contato no Kommo usando token de longa duração.
    Retorna True se encontrar, False caso contrário.
    """
    # Verificar se o Kommo está configurado
    if not settings.KOMMO_ENABLED:
        logger.info("Kommo não configurado (faltam KOMMO_BASE_URL ou KOMMO_ACCESS_TOKEN). Tratando todos os contatos como novos.")
        return False

    if not settings.KOMMO_ACCESS_TOKEN:
        logger.warning("KOMMO_ACCESS_TOKEN não configurado. Tratando contato como novo.")
        return False

    api_url = f"{settings.KOMMO_BASE_URL}/api/v4/contacts"
    headers = {
        "Authorization": f"Bearer {settings.KOMMO_ACCESS_TOKEN}",
        "Content-Type": "application/json"
    }
    params = {"query": phone}

    logger.info(f"Procurando contato no Kommo com o telefone: {phone}")

    try:
        response = requests.get(api_url, headers=headers, params=params)
        response.raise_for_status()
        data = response.json()

        if data and '_embedded' in data and data['_embedded']['contacts']:
            logger.info(f"Contato {phone} encontrado no Kommo - Status: [EXISTENTE]")
            return True
        else:
            logger.info(f"Contato {phone} não encontrado no Kommo - Status: [NOVO]")
            return False

    except requests.exceptions.RequestException as e:
        logger.error(f"Erro ao buscar contato no Kommo: {e}")
        if e.response:
            logger.error(f"Detalhes do erro: {e.response.text}")
        # Em caso de erro, trata como novo para não quebrar o fluxo
        return False

    api_url = f"{settings.KOMMO_BASE_URL}/api/v4/contacts"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }
    params = {"query": phone}

    logger.info(f"Procurando contato no Kommo com o telefone: {phone}")

    try:
        response = requests.get(api_url, headers=headers, params=params)
        response.raise_for_status()
        data = response.json()

        if data and '_embedded' in data and data['_embedded']['contacts']:
            logger.info(f"Contato {phone} encontrado no Kommo.")
            return True
        else:
            logger.info(f"Contato {phone} não encontrado no Kommo.")
            return False
    except requests.exceptions.RequestException as e:
        logger.error(f"Erro ao buscar contato no Kommo: {e.response.text if e.response else e}")
        return False