# app/main.py
import uvicorn
from fastapi import FastAPI, Request, Depends
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
import logging
from typing import List
from sqlalchemy.orm import Session
import json

# Importa o schema do novo arquivo
from app.schemas import ZApiWebhookPayload
# Importa a tarefa Celery
from app.bot.tasks import process_message_task
# Importa banco de dados
from app.database import get_db, create_tables, Lead, Conversation
from app.services import database_service
# Importa função para verificar/criar índice Redis
from app.bot.logic import check_and_recreate_redis_index

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Clara - API de Atendimento", version="2.0.1")

# Middleware simplificado para debug (nginx vai filtrar HTTP/2)
@app.middleware("http")
async def webhook_debug_middleware(request: Request, call_next):
    """Middleware para debug de webhooks - nginx já filtrou HTTP/2"""

    if request.url.path.startswith("/webhook"):
        logger.info(f"=== WEBHOOK CHEGOU VIA NGINX ===")
        logger.info(f"Path: {request.url.path}")
        logger.info(f"Method: {request.method}")
        logger.info(f"Client Host: {request.client.host if request.client else 'Unknown'}")

        # Verificar se nginx removeu os headers problemáticos
        connection_header = request.headers.get("connection", "").lower()
        upgrade_header = request.headers.get("upgrade", "").lower()

        if "upgrade" in connection_header or upgrade_header:
            logger.warning(f"⚠️  Nginx NÃO removeu headers de upgrade!")
            logger.warning(f"Connection: {connection_header}")
            logger.warning(f"Upgrade: {upgrade_header}")
        else:
            logger.info(f"✅ Headers de upgrade removidos pelo nginx")

        logger.info(f"Headers recebidos via nginx:")
        for name, value in request.headers.items():
            logger.info(f"  {name}: {value}")

        # Para POST, tentar capturar body
        if request.method == "POST":
            try:
                body = await request.body()
                logger.info(f"📦 Body length: {len(body)}")
                logger.info(f"📦 Body content: {body}")

                if body:
                    try:
                        decoded = body.decode('utf-8', errors='ignore')
                        logger.info(f"📦 Body decoded: {decoded}")

                        # Recriar request
                        from starlette.requests import Request as StarletteRequest

                        async def receive():
                            return {"type": "http.request", "body": body}

                        request._receive = receive

                    except Exception as decode_error:
                        logger.warning(f"Erro ao decodificar body: {decode_error}")
                else:
                    logger.error("💥 BODY AINDA VAZIO MESMO COM NGINX!")

            except Exception as body_error:
                logger.error(f"Erro ao ler body: {body_error}")

    response = await call_next(request)

    if request.url.path.startswith("/webhook"):
        logger.info(f"=== RESPONSE VIA NGINX ===")
        logger.info(f"Status Code: {response.status_code}")

    return response

# Criar tabelas na inicialização
@app.on_event("startup")
async def startup_event():
    create_tables()
    logger.info("Tabelas do banco de dados criadas/verificadas")

    # Verificar/criar índice Redis para RAG
    try:
        logger.info("Verificando índice Redis Vector Store...")
        if check_and_recreate_redis_index():
            logger.info("✅ Índice Redis Vector Store verificado/criado com sucesso")
        else:
            logger.warning("⚠️  Falha ao verificar/criar índice Redis - será tentado na primeira mensagem")
    except Exception as e:
        logger.error(f"❌ Erro ao verificar índice Redis no startup: {e}")
        logger.info("Sistema continuará funcionando - índice será criado quando necessário")


@app.get("/", summary="Endpoint de Verificação")
def read_root():
    return {"status": "ok", "message": "API da Clara está operacional."}


@app.post("/test-webhook", summary="Teste local de webhook")
async def test_webhook(request: Request):
    """Endpoint para testar webhooks localmente"""
    try:
        raw_body = await request.body()
        headers = dict(request.headers)

        logger.info("=== TESTE WEBHOOK ===")
        logger.info(f"Headers: {headers}")
        logger.info(f"Body: {raw_body}")

        if raw_body:
            try:
                json_data = await request.json()
                logger.info(f"JSON parseado: {json_data}")
                return {"status": "test_success", "received": json_data, "body_length": len(raw_body)}
            except Exception as e:
                decoded = raw_body.decode('utf-8', errors='ignore')
                return {"status": "test_json_error", "error": str(e), "raw_body": decoded}
        else:
            return {"status": "test_empty_body", "headers": headers}

    except Exception as e:
        logger.error(f"Erro no teste: {e}")
        return {"status": "test_error", "error": str(e)}


@app.get("/health", summary="Health Check")
def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "service": "clara-api",
        "version": "2.0.1",
        "timestamp": logger.handlers[0].formatter.formatTime(logger.makeRecord('', 0, '', 0, '', (), None)) if logger.handlers else "N/A"
    }


@app.post("/webhook/zapi-http1", summary="Webhook Z-API apenas HTTP/1.1")
async def handle_zapi_webhook_http1(request: Request):
    """
    Endpoint específico para Z-API que força HTTP/1.1 e rejeita upgrades
    """
    try:
        # Verificar tentativas de upgrade
        connection = request.headers.get("connection", "").lower()
        upgrade = request.headers.get("upgrade", "").lower()

        if "upgrade" in connection or upgrade:
            logger.warning("🚨 Tentativa de upgrade detectada no endpoint HTTP/1.1")
            return {
                "status": "upgrade_rejected",
                "message": "Este endpoint não suporta upgrades. Use HTTP/1.1 puro.",
                "received_headers": {
                    "connection": connection,
                    "upgrade": upgrade
                }
            }

        # Processar normalmente
        raw_body = await request.body()
        logger.info(f"=== WEBHOOK HTTP/1.1 RECEBIDO ===")
        logger.info(f"Body length: {len(raw_body)}")
        logger.info(f"Body: {raw_body}")

        if not raw_body:
            logger.error("Body ainda vazio mesmo sem upgrade!")
            return {"status": "still_empty", "headers": dict(request.headers)}

        # Parse JSON
        json_data = json.loads(raw_body.decode('utf-8'))
        logger.info(f"✅ JSON parseado com sucesso: {json_data}")

        # Processar webhook normalmente
        phone = json_data.get('phone') or json_data.get('chatId') or 'unknown'

        # Enfileirar tarefa
        from app.bot.tasks import accumulate_and_process_message_task
        accumulate_and_process_message_task.delay(json_data)

        return {
            "status": "success_http1", 
            "detail": "Webhook processado via HTTP/1.1", 
            "phone": phone,
            "body_length": len(raw_body)
        }

    except json.JSONDecodeError as e:
        logger.error(f"Erro JSON: {e}")
        return {"status": "json_error", "error": str(e), "raw_body": raw_body.decode('utf-8', errors='ignore')[:500]}
    except Exception as e:
        logger.error(f"Erro geral: {e}")
        return {"status": "error", "error": str(e)}


@app.post("/webhook/zapi-raw", summary="Debug EXTREMO - Captura tudo sem processamento")
async def debug_zapi_raw(request: Request):
    """Endpoint de debug extremo - captura tudo sem tentar fazer parse"""
    try:
        # Informações básicas da requisição
        headers = dict(request.headers)
        method = request.method
        url = str(request.url)
        query_params = dict(request.query_params)
        client_info = f"{request.client.host}:{request.client.port}" if request.client else "Unknown"

        logger.info("=== DEBUG EXTREMO RAW ===")
        logger.info(f"Client: {client_info}")
        logger.info(f"Method: {method}")
        logger.info(f"URL: {url}")
        logger.info(f"Query Params: {query_params}")

        # Body bruto - múltiplas tentativas
        raw_body = await request.body()

        logger.info(f"Raw body length: {len(raw_body)}")
        logger.info(f"Raw body type: {type(raw_body)}")
        logger.info(f"Raw body hex: {raw_body.hex() if raw_body else 'EMPTY'}")
        logger.info(f"Raw body: {raw_body}")

        # Tentar decodificar de várias formas
        decoded_body = None
        if raw_body:
            try:
                decoded_body = raw_body.decode('utf-8', errors='ignore')
                logger.info(f"UTF-8 decoded: {decoded_body}")
            except Exception as e:
                logger.warning(f"Erro UTF-8 decode: {e}")

            try:
                decoded_body = raw_body.decode('latin1', errors='ignore')
                logger.info(f"Latin1 decoded: {decoded_body}")
            except Exception as e:
                logger.warning(f"Erro Latin1 decode: {e}")
        else:
            logger.error("BODY COMPLETAMENTE VAZIO - PROBLEMA CRÍTICO!")

        # Tentar form data
        form_data = None
        try:
            # Recreate request for form parsing
            from starlette.requests import Request as StarletteRequest

            async def receive():
                return {"type": "http.request", "body": raw_body}

            new_request = StarletteRequest(request.scope, receive)
            form_data = await new_request.form()
            logger.info(f"Form data encontrada: {dict(form_data)}")
        except Exception as e:
            logger.info(f"Não é form data: {e}")

        # Verificar se é JSON válido
        json_data = None
        if decoded_body:
            try:
                json_data = json.loads(decoded_body)
                logger.info(f"JSON válido encontrado: {json_data}")
            except Exception as e:
                logger.info(f"Não é JSON válido: {e}")

        logger.info("=== FIM DEBUG EXTREMO ===")

        return {
            "status": "raw_debug_success",
            "timestamp": str(logger),
            "client": client_info,
            "method": method,
            "url": url,
            "headers": headers,
            "query_params": query_params,
            "body_info": {
                "length": len(raw_body),
                "empty": len(raw_body) == 0,
                "hex": raw_body.hex() if raw_body else None,
                "decoded_utf8": decoded_body,
                "is_json": json_data is not None,
                "json_data": json_data
            },
            "form_data": dict(form_data) if form_data else None,
            "diagnostic": "BODY_EMPTY" if len(raw_body) == 0 else "BODY_PRESENT"
        }

    except Exception as e:
        logger.error(f"Erro CRÍTICO no debug raw: {e}")
        logger.error(f"Exception type: {type(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        return {"status": "raw_debug_error", "error": str(e), "error_type": str(type(e))}


@app.post("/webhook/zapi-debug", summary="Debug - Captura payload bruto da Z-API")
async def debug_zapi_webhook(request: Request):
    """Endpoint temporário para debug - captura qualquer payload JSON"""
    try:
        # Capturar primeiro o body bruto
        raw_body = await request.body()

        logger.info(f"=== DEBUG PAYLOAD BRUTO ===")
        logger.info(f"Headers: {dict(request.headers)}")
        logger.info(f"Método: {request.method}")
        logger.info(f"URL: {request.url}")
        logger.info(f"Content-Length: {request.headers.get('content-length', 'N/A')}")
        logger.info(f"Raw body: {raw_body}")
        logger.info(f"Raw body (decoded): {raw_body.decode('utf-8', errors='ignore')}")

        if not raw_body:
            logger.warning("BODY VAZIO!")
            return {"status": "debug_warning", "message": "Body vazio recebido"}

        # Tentar fazer parse JSON
        try:
            payload = await request.json()
            logger.info(f"JSON parseado: {payload}")
            logger.info(f"Tipo do payload: {type(payload)}")
            logger.info(f"Chaves do payload: {list(payload.keys()) if isinstance(payload, dict) else 'N/A'}")
        except Exception as json_error:
            logger.error(f"ERRO JSON PARSE: {json_error}")
            return {"status": "debug_error", "error": f"Não conseguiu fazer parse JSON: {str(json_error)}", "raw_body": raw_body.decode('utf-8', errors='ignore')}

        # Log específico para entender diferentes tipos de mensagem
        if isinstance(payload, dict):
            message_type = payload.get('type', 'TIPO_NAO_ENCONTRADO')
            logger.info(f"Tipo da mensagem: {message_type}")

            # Verificar todas as possíveis formas de arquivo
            if 'fileUrl' in payload and payload['fileUrl']:
                logger.info(f"ARQUIVO DETECTADO (fileUrl) - URL: {payload['fileUrl']}")
                logger.info(f"Caption/Legenda: {payload.get('caption', 'SEM_LEGENDA')}")

            if 'file_url' in payload and payload['file_url']:
                logger.info(f"ARQUIVO DETECTADO (file_url) - URL: {payload['file_url']}")

            if 'text' in payload:
                logger.info(f"Campo text: {payload.get('text')}")

            if 'message' in payload:
                logger.info(f"Campo message: {payload.get('message')}")

            if 'audio' in payload:
                logger.info(f"Campo audio: {payload.get('audio')}")
                if isinstance(payload['audio'], dict):
                    logger.info(f"Detalhes do áudio: {payload['audio']}")

            if 'image' in payload:
                logger.info(f"Campo image: {payload.get('image')}")

            if 'document' in payload:
                logger.info(f"Campo document: {payload.get('document')}")

            # Log de campos que podem conter URLs
            for key in ['url', 'downloadUrl', 'link', 'src']:
                if key in payload and payload[key]:
                    logger.info(f"Campo {key}: {payload[key]}")

            logger.info(f"fromMe: {payload.get('fromMe', 'NAO_INFORMADO')}")
            logger.info(f"status: {payload.get('status', 'NAO_INFORMADO')}")
            logger.info(f"phone: {payload.get('phone', 'NAO_INFORMADO')}")

        logger.info(f"=== FIM DEBUG ===")
        return {"status": "debug_ok", "received": payload}
    except Exception as e:
        logger.error(f"Erro ao processar payload debug: {e}")
        return {"status": "debug_error", "error": str(e)}

@app.post("/webhook/zapi", summary="Recebe e enfileira Webhooks da Z-API com debounce")
async def handle_zapi_webhook(request: Request):
    """
    Endpoint mais flexível que aceita qualquer payload JSON da Z-API
    e tenta processar da melhor forma possível
    """
    try:
        # Informações detalhadas da requisição
        client_info = f"{request.client.host}:{request.client.port}" if request.client else "Unknown"
        headers = dict(request.headers)

        logger.info(f"=== WEBHOOK RECEBIDO ===")
        logger.info(f"Cliente: {client_info}")
        logger.info(f"Headers: {headers}")
        logger.info(f"Content-Length: {request.headers.get('content-length', 'N/A')}")
        logger.info(f"Content-Type: {request.headers.get('content-type', 'N/A')}")
        logger.info(f"User-Agent: {request.headers.get('user-agent', 'N/A')}")

        # Primeiro, pegar o conteúdo bruto
        raw_body = await request.body()
        logger.info(f"Body length real: {len(raw_body)}")
        logger.info(f"Body raw (primeiros 500 chars): {raw_body[:500]}")
        logger.info(f"Body raw completo: {raw_body}")

        # DIAGNÓSTICO DETALHADO se body vazio
        if not raw_body:
            logger.error("🚨 PROBLEMA CRÍTICO: Payload vazio recebido!")
            logger.error(f"Content-Length header indica: {request.headers.get('content-length', 'N/A')} bytes")
            logger.error("Possíveis causas:")
            logger.error("1. Proxy/nginx consumindo o body")
            logger.error("2. Configuração incorreta da Z-API")
            logger.error("3. Problema de rede/firewall")
            logger.error("4. Header HTTP/2 upgrade causando conflito")

            # Verificar headers problemáticos
            if 'upgrade' in headers:
                logger.error(f"⚠️  Header 'upgrade' detectado: {headers['upgrade']}")
            if 'http2-settings' in headers:
                logger.error(f"⚠️  Header 'http2-settings' detectado - pode causar problemas")

            return {
                "status": "error", 
                "detail": "Payload vazio - verificar configuração de proxy/webhook",
                "diagnostic": {
                    "content_length_header": request.headers.get('content-length'),
                    "body_actual_length": len(raw_body),
                    "headers": headers,
                    "client": client_info
                }
            }

        # Tentar diferentes métodos de parse
        raw_payload = None

        # Método 1: JSON direto do request
        try:
            # Recriar request para JSON parse
            from starlette.requests import Request as StarletteRequest

            async def receive():
                return {"type": "http.request", "body": raw_body}

            temp_request = StarletteRequest(request.scope, receive)
            raw_payload = await temp_request.json()
            logger.info(f"✅ JSON parseado via request.json(): {raw_payload}")
        except Exception as json_error1:
            logger.warning(f"Método 1 falhou - request.json(): {json_error1}")

            # Método 2: JSON direto do body decodificado
            try:
                decoded_body = raw_body.decode('utf-8', errors='ignore')
                raw_payload = json.loads(decoded_body)
                logger.info(f"✅ JSON parseado via json.loads(): {raw_payload}")
            except Exception as json_error2:
                logger.warning(f"Método 2 falhou - json.loads(): {json_error2}")
                logger.error(f"Body decodificado: {raw_body.decode('utf-8', errors='ignore')}")
                return {
                    "status": "error", 
                    "detail": f"Payload não é JSON válido. Erro 1: {str(json_error1)}, Erro 2: {str(json_error2)}",
                    "raw_body": raw_body.decode('utf-8', errors='ignore')[:1000]  # Limitar tamanho
                }

        # Verificar se o payload tem dados relevantes
        if not raw_payload or not isinstance(raw_payload, dict):
            logger.warning(f"Payload inválido ou vazio: {raw_payload}")
            return {"status": "ignored", "detail": "Payload inválido ignorado"}

        # Tentar criar o objeto validado, mas aceitar mesmo se falhar
        phone = 'unknown'
        try:
            validated_payload = ZApiWebhookPayload(**raw_payload)
            phone = validated_payload.phone or 'unknown'
            logger.info(f"✅ Payload validado com sucesso para telefone: {phone}")
        except Exception as validation_error:
            logger.warning(f"Erro na validação do payload, mas continuando: {validation_error}")
            # Usar o payload bruto e tentar extrair o telefone de várias formas
            phone = raw_payload.get('phone') or raw_payload.get('chatId') or raw_payload.get('from') or 'unknown'
            logger.info(f"📞 Telefone extraído sem validação: {phone}")

        logger.info(f"🚀 Webhook processando para {phone}. Implementando debounce de 20 segundos...")

        # Importa tarefas aqui para evitar dependência circular
        from app.bot.tasks import accumulate_and_process_message_task

        # Sempre usar o payload bruto para garantir que nada se perde
        accumulate_and_process_message_task.delay(raw_payload)

        return {"status": "queued", "detail": "Mensagem recebida e agendada para processamento com debounce.", "phone": phone}

    except Exception as e:
        logger.error(f"❌ Erro CRÍTICO ao processar webhook: {e}")
        logger.error(f"Tipo do erro: {type(e)}")
        import traceback
        logger.error(f"Stack trace: {traceback.format_exc()}")
        return {"status": "error", "detail": f"Erro crítico: {str(e)}"}


# === INTERFACE ADMINISTRATIVA DE LEADS ===

@app.get("/admin", response_class=HTMLResponse, summary="Interface administrativa de leads")
async def admin_interface():
    """Interface web para gerenciar leads e conversas"""
    html_content = """
    <!DOCTYPE html>
    <html lang="pt-BR">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Clara - Administração de Leads</title>
        <style>
            body { font-family: Arial, sans-serif; margin: 20px; background: #f5f5f5; }
            .container { max-width: 1200px; margin: 0 auto; }
            .header { background: #2c3e50; color: white; padding: 20px; border-radius: 10px; margin-bottom: 20px; }
            .leads-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 20px; }
            .lead-card { background: white; padding: 15px; border-radius: 8px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }
            .lead-status { padding: 5px 10px; border-radius: 15px; font-size: 12px; font-weight: bold; }
            .status-NOVO { background: #e74c3c; color: white; }
            .status-EXISTENTE { background: #f39c12; color: white; }
            .status-QUALIFICADO { background: #27ae60; color: white; }
            .lead-phone { font-weight: bold; color: #2c3e50; }
            .lead-summary { margin-top: 10px; color: #666; font-style: italic; }
            .lead-date { font-size: 12px; color: #999; margin-top: 10px; }
            .stats { display: flex; gap: 20px; margin-bottom: 30px; }
            .stat-card { background: white; padding: 20px; border-radius: 8px; flex: 1; text-align: center; }
            .stat-number { font-size: 2em; font-weight: bold; color: #2c3e50; }
            .stat-label { color: #666; margin-top: 5px; }
            .refresh-btn { background: #3498db; color: white; padding: 10px 20px; border: none; border-radius: 5px; cursor: pointer; }
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1>🤖 Clara - Administração de Leads</h1>
                <p>Gerencie todos os leads e conversas do WhatsApp</p>
            </div>

            <div class="stats" id="stats">
                <div class="stat-card">
                    <div class="stat-number" id="total-leads">-</div>
                    <div class="stat-label">Total de Leads</div>
                </div>
                <div class="stat-card">
                    <div class="stat-number" id="new-leads">-</div>
                    <div class="stat-label">Leads Novos</div>
                </div>
                <div class="stat-card">
                    <div class="stat-number" id="qualified-leads">-</div>
                    <div class="stat-label">Qualificados</div>
                </div>
            </div>

            <button class="refresh-btn" onclick="loadLeads()">🔄 Atualizar</button>

            <div class="leads-grid" id="leads-container">
                <p>Carregando leads...</p>
            </div>
        </div>

        <script>
            async function loadLeads() {
                try {
                    const response = await fetch('/api/leads');
                    const leads = await response.json();

                    // Atualizar estatísticas
                    document.getElementById('total-leads').textContent = leads.length;
                    document.getElementById('new-leads').textContent = leads.filter(l => l.status === 'NOVO').length;
                    document.getElementById('qualified-leads').textContent = leads.filter(l => l.status === 'QUALIFICADO').length;

                    // Renderizar leads
                    const container = document.getElementById('leads-container');
                    container.innerHTML = leads.map(lead => `
                        <div class="lead-card">
                            <div style="display: flex; justify-content: space-between; align-items: center;">
                                <span class="lead-phone">📱 ${lead.phone}</span>
                                <span class="lead-status status-${lead.status}">${lead.status}</span>
                            </div>
                            <div><strong>Nome:</strong> ${lead.name || 'Não informado'}</div>
                            <div><strong>Interesse:</strong> ${lead.interest_type || 'A identificar'}</div>
                            <div class="lead-summary">${lead.summary || 'Aguardando mais informações...'}</div>
                            <div class="lead-date">
                                <strong>Primeiro contato:</strong> ${new Date(lead.first_contact).toLocaleString('pt-BR')}<br>
                                <strong>Último contato:</strong> ${new Date(lead.last_contact).toLocaleString('pt-BR')}
                            </div>
                        </div>
                    `).join('');
                } catch (error) {
                    console.error('Erro ao carregar leads:', error);
                    document.getElementById('leads-container').innerHTML = '<p>Erro ao carregar leads</p>';
                }
            }

            // Carregar leads na inicialização
            loadLeads();

            // Atualizar automaticamente a cada 30 segundos
            setInterval(loadLeads, 30000);
        </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)

@app.get("/api/leads", summary="API para buscar todos os leads")
async def get_leads():
    """Retorna todos os leads com suas informações"""
    leads = database_service.get_all_leads()
    return [
        {
            "id": lead.id,
            "phone": lead.phone,
            "name": lead.name,
            "status": lead.status,
            "interest_type": lead.interest_type,
            "summary": lead.summary,
            "first_contact": lead.first_contact,
            "last_contact": lead.last_contact
        }
        for lead in leads
    ]

@app.get("/api/leads/{lead_id}/conversations", summary="API para buscar conversas de um lead")
async def get_lead_conversations(lead_id: int):
    """Retorna todas as conversas de um lead específico"""
    conversations = database_service.get_lead_conversations(lead_id)
    return [
        {
            "id": conv.id,
            "message": conv.message,
            "is_from_user": conv.is_from_user,
            "timestamp": conv.timestamp
        }
        for conv in conversations
    ]

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)