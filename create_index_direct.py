#!/usr/bin/env python3
# create_index_direct.py - Script para criar índice diretamente

import os
import sys
sys.path.append('/code')

from app.config import settings
from langchain_core.documents import Document
from langchain_openai import OpenAIEmbeddings
from langchain_redis.vectorstores import Redis as RedisVectorStore
import redis

def create_index():
    try:
        print("🔧 Criando índice Redis diretamente...")

        # Remover índice existente se houver
        try:
            redis_client = redis.from_url(settings.REDIS_URL)
            redis_client.ft("clinica_ls").dropindex(delete_documents=True)
            print("🗑️ Índice anterior removido")
        except:
            print("ℹ️ Nenhum índice anterior encontrado")

        # Dados da clínica
        docs = [
            Document(
                page_content="Clínica LS Dermatologia. Dra Larissa, dermatologista com 18 anos de experiência. Consulta dermatológica R$ 690, avaliação estética R$ 400, avaliação cirúrgica R$ 400.",
                metadata={"source": "info_basica"}
            ),
            Document(
                page_content="Procedimentos: Botox R$ 1600+, Preenchimento R$ 1800+, Bioestimulador R$ 2450+, Skinbooster R$ 1200+. Horário: seg-sex 9h-19h30.",
                metadata={"source": "procedimentos"}
            ),
            Document(
                page_content="Tecnologias: Solon (laser), Megaderme Duo (RF microagulhada), Atria 2 (ultrassom), Quadripico (picossegundos). Tratamentos: acne, melasma, queda cabelo, rejuvenescimento.",
                metadata={"source": "tecnologias"}
            )
        ]

        # Criar índice
        embeddings = OpenAIEmbeddings(api_key=settings.OPENAI_API_KEY)
        vectorstore = RedisVectorStore.from_documents(
            documents=docs,
            embedding=embeddings,
            index_name="clinica_ls",
            redis_url=settings.REDIS_URL
        )

        print("✅ Índice criado com sucesso!")
        return True

    except Exception as e:
        print(f"❌ Erro: {e}")
        return False

if __name__ == "__main__":
    create_index()
