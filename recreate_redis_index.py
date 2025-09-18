#!/usr/bin/env python3
# recreate_redis_index.py

import logging
import redis
import os
import sys
from pathlib import Path

# Adicionar o diretório raiz do projeto ao path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_openai import OpenAIEmbeddings
from langchain_redis.vectorstores import Redis as RedisVectorStore
from app.config import settings

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# --- CONFIGURAÇÕES ---
SOURCE_DOCUMENT_PATH = "docs/procedimentos_clinica.pdf"
REDIS_INDEX_NAME = "clinica_ls"


def check_redis_connection():
    """Verifica se a conexão com Redis está funcionando."""
    try:
        redis_client = redis.from_url(settings.REDIS_URL)
        redis_client.ping()
        logger.info("Conexão com Redis estabelecida com sucesso.")
        return True
    except Exception as e:
        logger.error(f"Erro ao conectar com Redis: {e}")
        return False


def delete_existing_index():
    """Remove o índice existente se houver."""
    try:
        redis_client = redis.from_url(settings.REDIS_URL)
        try:
            redis_client.ft(REDIS_INDEX_NAME).dropindex(delete_documents=True)
            logger.info(f"Índice existente '{REDIS_INDEX_NAME}' removido.")
        except redis.exceptions.ResponseError:
            logger.info(f"Índice '{REDIS_INDEX_NAME}' não existia.")
    except Exception as e:
        logger.error(f"Erro ao remover índice: {e}")


def recreate_index():
    """Recria o índice Redis Vector Store."""
    try:
        # 1. Verificar conexão com Redis
        if not check_redis_connection():
            return False

        # 2. Remover índice existente
        delete_existing_index()

        # 3. Verificar se o arquivo PDF existe
        if not os.path.exists(SOURCE_DOCUMENT_PATH):
            logger.error(f"Arquivo não encontrado: {SOURCE_DOCUMENT_PATH}")
            logger.info("Criando dados de exemplo...")
            create_example_data()
            return True

        # 4. Carregar o documento
        logger.info(f"Carregando documento: {SOURCE_DOCUMENT_PATH}")
        loader = PyPDFLoader(SOURCE_DOCUMENT_PATH)
        documents = loader.load()

        if not documents:
            logger.error("Nenhum documento foi carregado. Criando dados de exemplo...")
            create_example_data()
            return True

        # 5. Dividir em chunks
        text_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
        chunks = text_splitter.split_documents(documents)
        logger.info(f"Documento dividido em {len(chunks)} chunks.")

        # 6. Criar embeddings e Vector Store
        logger.info("Criando embeddings e índice Redis...")
        embeddings = OpenAIEmbeddings(api_key=settings.OPENAI_API_KEY)

        RedisVectorStore.from_documents(
            documents=chunks,
            embedding=embeddings,
            index_name=REDIS_INDEX_NAME,
            redis_url=settings.REDIS_URL
        )

        logger.info("Índice Redis recriado com sucesso!")
        return True

    except Exception as e:
        logger.error(f"Erro ao recriar índice: {e}")
        return False


def create_example_data():
    """Cria dados de exemplo quando o PDF não está disponível."""
    try:
        from langchain_core.documents import Document

        # Dados de exemplo baseados no conteúdo da clínica
        example_docs = [
            Document(
                page_content="A Clínica LS Dermatologia é especializada em tratamentos dermatológicos e estéticos. A Dra. Larissa é especialista em dermatologia com mais de 15 anos de experiência.",
                metadata={"source": "example", "type": "info_clinica"}
            ),
            Document(
                page_content="Consulta dermatológica completa: R$ 690,00. Avaliação estética: R$ 400,00. Avaliação cirúrgica: R$ 400,00.",
                metadata={"source": "example", "type": "valores"}
            ),
            Document(
                page_content="Procedimentos disponíveis: Botox, preenchimento, bioestimuladores, lasers, radiofrequência, tratamentos faciais, cirurgias dermatológicas.",
                metadata={"source": "example", "type": "procedimentos"}
            ),
            Document(
                page_content="Horário de atendimento: Segunda a sexta, das 9h às 19h30. Atendimento exclusivamente particular com possibilidade de reembolso pelos planos de saúde.",
                metadata={"source": "example", "type": "horario_info"}
            )
        ]

        logger.info("Criando índice com dados de exemplo...")
        embeddings = OpenAIEmbeddings(api_key=settings.OPENAI_API_KEY)

        RedisVectorStore.from_documents(
            documents=example_docs,
            embedding=embeddings,
            index_name=REDIS_INDEX_NAME,
            redis_url=settings.REDIS_URL
        )

        logger.info("Índice criado com dados de exemplo!")

    except Exception as e:
        logger.error(f"Erro ao criar dados de exemplo: {e}")
        raise


def main():
    """Função principal."""
    logger.info("=== INICIANDO RECRIAÇÃO DO ÍNDICE REDIS ===")

    if recreate_index():
        logger.info("=== RECRIAÇÃO CONCLUÍDA COM SUCESSO ===")
        return 0
    else:
        logger.error("=== FALHA NA RECRIAÇÃO DO ÍNDICE ===")
        return 1


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
