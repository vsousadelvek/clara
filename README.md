# Clara – Assistente Virtual (Clínica LS Dermatologia)

Clara é uma assistente virtual baseada em IA que automatiza o primeiro atendimento via WhatsApp da Clínica LS Dermatologia. Ela recebe webhooks da Z-API, processa mensagens com LangChain + OpenAI (GPT-4o/Whisper), consulta CRM (Kommo), mantém histórico no Redis e responde ao paciente de forma humanizada.

Sumário
- Visão geral e arquitetura
- Tecnologias
- Requisitos
- Configuração (.env)
- Executando localmente (API + Worker Celery + Redis)
- Executando com Docker Compose
- Endpoints da API
- Fluxo de processamento (como funciona)
- Base de conhecimento (Vector Store no Redis)
- Observabilidade e logs
- Troubleshooting (erros comuns)
- Perguntas frequentes (FAQ)

Visão geral e arquitetura
- FastAPI recebe webhooks da Z-API (WhatsApp) e imediatamente enfileira uma tarefa Celery.
- O Worker Celery processa a mensagem: identifica tipo (texto/áudio/imagem/documento), aciona Whisper para transcrição de áudio, consulta o Kommo para saber se o contato já existe, usa LangChain + OpenAI com RAG (Redis Vector Store) para gerar a resposta, envia a resposta de volta via Z-API e salva o histórico da conversa no Redis.
- Fora do horário de atendimento, a Clara envia uma mensagem padrão e registra o contato para retorno da equipe.

Tecnologias
- Framework: FastAPI, Uvicorn (dev), Gunicorn + UvicornWorker (prod Dockerfile)
- IA/RAG: LangChain, OpenAI (ChatGPT gpt-4o e Whisper), LangChain Redis, OpenAI Embeddings
- Fila de tarefas: Celery (broker/backend: Redis)
- Persistência/Memória: Redis (histórico de chat + Vector Store)
- Integrações: Z-API (WhatsApp), Kommo (CRM)
- Container: Docker, Docker Compose

Requisitos
- Python 3.11+
- Docker e Docker Compose (para execução com containers)
- Redis acessível (local ou via container)
- Chaves de API válidas: OpenAI, Z-API, Kommo

Configuração (.env)
Crie um arquivo .env na raiz do projeto com as variáveis abaixo. Exemplos de valores:

OPENAI_API_KEY=sk-...sua_chave...

# Z-API (WhatsApp)
ZAPI_INSTANCE_ID=xxxxxxxxxxxxxxxx
ZAPI_CLIENT_TOKEN=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
# A URL base é montada automaticamente como https://api.z-api.io/v2/instances/{ZAPI_INSTANCE_ID}

# Kommo CRM
KOMMO_BASE_URL=https://seusubdominio.kommo.com
KOMMO_INTEGRATION_ID=xxxxxxxxxxxxxxxx
KOMMO_SECRET_KEY=xxxxxxxxxxxxxxxx
KOMMO_AUTH_CODE=xxxxxxxxxxxxxxxx
# Ajuste o redirect_uri diretamente no código da integração do Kommo, se necessário.

# Redis
# Para execução local com Redis local: redis://localhost:6379/0
# Para Docker Compose (nome do serviço redis): redis://redis:6379/0
REDIS_URL=redis://localhost:6379/0

Observação importante
- O código faz referência a settings.REDIS_URL (em vários módulos) e às variáveis do Kommo (KOMMO_INTEGRATION_ID, KOMMO_SECRET_KEY, KOMMO_AUTH_CODE). Garanta que essas variáveis existam no ambiente (.env).
- Caso sua versão de app/config.py não exponha REDIS_URL e as chaves do Kommo na classe Settings, mantenha-as no .env. Se necessário, ajuste app/config.py para ler essas variáveis (boa prática), mas este repositório documenta aqui como configurá-las via .env.

Executando localmente (sem Docker)
1) Criar ambiente virtual e instalar dependências:
- python -m venv venv
- No Windows PowerShell: venv\Scripts\Activate.ps1
- pip install -r requirements.txt

2) Subir/garantir Redis em execução:
- Opção A (Docker rápido): docker run --name redis_local -p 6379:6379 -d redis:alpine
- Opção B (instalação nativa): instale e rode o Redis na porta 6379
- Ajuste REDIS_URL no .env conforme necessário

3) (Opcional) Carregar base de conhecimento no Redis Vector Store:
- Coloque seu PDF em docs/procedimentos_clinica.pdf
- python load_data_into_redis.py

4) Iniciar a API (porta 8000):
- uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

5) Iniciar o Worker Celery (em outro terminal):
- celery -A app.celery_app.celery worker --loglevel=info

Executando com Docker Compose
1) Crie o arquivo .env na raiz (conforme seção acima).
2) Suba os serviços:
- docker-compose up -d --build
3) Serviços expostos:
- API: http://localhost:8000
- Redis: localhost:6379
4) Ver logs:
- docker-compose logs -f clara-api
- docker-compose logs -f clara-worker
- docker-compose logs -f redis
5) Parar serviços:
- docker-compose down

Endpoints da API
- GET /  -> healthcheck/status. Exemplo de resposta: {"status": "ok", "message": "API da Clara está operacional."}
- POST /webhook/zapi -> recebe webhooks da Z-API e enfileira tarefa Celery.
  Payload esperado (campos com alias):
  {
    "phone": "+5511999999999",
    "type": "chat" | "audio" | "image" | "document",
    "message": "Texto (para type=chat)",
    "fileUrl": "URL pública do arquivo (para audio/image/document)",
    "caption": "Legenda opcional"
  }
  Resposta: {"status": "queued", "detail": "Mensagem recebida e agendada para processamento."}

Fluxo de processamento (como funciona)
- API (app.main): recebe payload, valida via Pydantic (ZApiWebhookPayload) e chama process_message_task.delay(payload.dict(by_alias=True)).
- Tarefa Celery (app.bot.tasks.process_message_task): reconstrói payload, chama get_ai_response e save_conversation_history.
- Lógica (app.bot.logic.get_ai_response):
  1) Verifica horário (app.utils.time_utils.is_outside_business_hours). Se fora, envia mensagem padrão via Z-API e encerra.
  2) Normaliza entrada por tipo:
     - chat: usa message
     - audio: baixa de fileUrl e transcreve com Whisper (openai)
     - image: usa caption e inclui image_url para o modelo
     - document: registra mensagem informativa com a legenda
  3) Verifica se contato existe no Kommo (existing vs novo) e monta memória da conversa (app.bot.memory via RedisChatMessageHistory).
  4) Executa RAG com LangChain (ChatOpenAI gpt-4o + Redis Vector Store index "clinica_ls").

## 🔧 Gerenciamento do Índice Redis

Se você receber o erro "No such index clinica_ls", use estes comandos:
  5) Envia resposta ao usuário via Z-API e retorna textos para salvar histórico.
- Histórico (app.bot.logic.save_conversation_history): persiste turno no Redis via LangChain Redis chat history.

Base de conhecimento (Vector Store no Redis)
- Script: load_data_into_redis.py
- Espera um PDF em docs/procedimentos_clinica.pdf.
- Divide em chunks (RecursiveCharacterTextSplitter), gera embeddings (OpenAIEmbeddings) e grava no índice clinica_ls no Redis definido por REDIS_URL.
- Antes de rodar, verifique OPENAI_API_KEY e REDIS_URL.

Observabilidade e logs
- Logs de API/worker: via stdout. Em Docker Compose, use docker-compose logs -f <serviço>.
- Níveis de log: INFO por padrão; erros exibem stacktrace no worker.
- Z-API/Kommo/Whisper/Redis registram eventos de sucesso/erro nos respectivos serviços.

Troubleshooting (erros comuns)
- AttributeError: 'Settings' object has no attribute 'REDIS_URL'
  - Causa: settings.REDIS_URL é referenciado em vários módulos, mas não está exposto em app/config.py.
  - Solução: garanta REDIS_URL no .env e, se necessário, adicione REDIS_URL na classe Settings em app/config.py (ou exporte a variável de ambiente no processo de execução).
- 401/403 ao enviar mensagem via Z-API
  - Verifique ZAPI_INSTANCE_ID e ZAPI_CLIENT_TOKEN; confira se a instância está ativa.
- Falha ao autenticar no Kommo
  - Revise KOMMO_BASE_URL, KOMMO_INTEGRATION_ID, KOMMO_SECRET_KEY, KOMMO_AUTH_CODE; o redirect_uri deve coincidir com o cadastrado na integração.
- Erro ao transcrever áudio (Whisper)
  - Verifique OPENAI_API_KEY e o tipo/formato do arquivo; confirme se a URL é pública e acessível.
- Erro de conexão com Redis
  - Confirme se o serviço está em execução e se REDIS_URL aponta corretamente (localhost vs redis no Compose).
- Porta 8000 ocupada
  - Ajuste a porta no comando uvicorn ou no mapeamento do docker-compose.

FAQ
- Qual modelo é usado? ChatOpenAI com gpt-4o (LangChain) para respostas; Whisper (openai) para transcrição.
- Qual índice do Vector Store? clinica_ls (Redis).
- A Clara atende fora do horário? Envia uma mensagem de acolhimento e registra para retorno.
- Preciso do Kommo para funcionar? Sem Kommo, a Clara assume contato "novo" por padrão (função retorna False em falha) e segue o atendimento.

Execução em produção (Dockerfile)
- A imagem usa Python 3.11-slim, instala requirements e executa Gunicorn com UvicornWorker em 0.0.0.0:8000.
- No Compose de desenvolvimento, a API roda com uvicorn --reload para hot-reload.

Licença
- Uso interno da Clínica LS Dermatologia. Ajuste conforme a necessidade da sua organização.