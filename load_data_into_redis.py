# load_data_into_redis.py

import logging
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_openai import OpenAIEmbeddings
from langchain_redis.vectorstores import Redis as RedisVectorStore
from app.config import settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# --- CONFIGURAÇÕES ---
# Coloque o caminho para o seu arquivo de conhecimento aqui
SOURCE_DOCUMENT_PATH = "docs/procedimentos_clinica.pdf"
# Nome do índice que será criado no Redis
REDIS_INDEX_NAME = "clinica_ls"


def main():
    """
    Função principal para carregar, processar e armazenar o documento no Redis.
    """
    try:
        # 1. Carregar o documento
        logger.info(f"Carregando o documento: {SOURCE_DOCUMENT_PATH}")
        loader = PyPDFLoader(SOURCE_DOCUMENT_PATH)
        documents = loader.load()

        if not documents:
            logger.error("Nenhum documento foi carregado. Verifique o caminho do arquivo.")
            return

        # 2. Dividir o documento em chunks
        text_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
        chunks = text_splitter.split_documents(documents)
        logger.info(f"Documento dividido em {len(chunks)} chunks.")

        # 3. Inicializar o modelo de embeddings da OpenAI
        embeddings = OpenAIEmbeddings(api_key=settings.OPENAI_API_KEY)

        # 4. Criar o Vector Store no Redis e fazer a ingestão dos dados
        logger.info("Iniciando a ingestão de dados no Redis Vector Store...")
        RedisVectorStore.from_documents(
            documents=chunks,
            embedding=embeddings,
            index_name=REDIS_INDEX_NAME,
            redis_url=settings.REDIS_URL
        )
        logger.info("Ingestão de dados concluída com sucesso!")

    except Exception as e:
        logger.error(f"Ocorreu um erro durante a ingestão de dados: {e}")

if __name__ == "__main__":
    # Crie uma pasta 'docs' na raiz do projeto e coloque seu PDF lá.
    main()