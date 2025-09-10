# app/main.py
import uvicorn
from fastapi import FastAPI, Request, Depends
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
import logging
from typing import List
from sqlalchemy.orm import Session

# Importa o schema do novo arquivo
from app.schemas import ZApiWebhookPayload
# Importa a tarefa Celery
from app.bot.tasks import process_message_task
# Importa banco de dados
from app.database import get_db, create_tables, Lead, Conversation
from app.services import database_service

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Clara - API de Atendimento", version="2.0.1")

# Criar tabelas na inicialização
@app.on_event("startup")
async def startup_event():
    create_tables()
    logger.info("Tabelas do banco de dados criadas/verificadas")


@app.get("/", summary="Endpoint de Verificação")
def read_root():
    return {"status": "ok", "message": "API da Clara está operacional."}


@app.post("/webhook/zapi-debug", summary="Debug - Captura payload bruto da Z-API")
async def debug_zapi_webhook(request: Request):
    """Endpoint temporário para debug - captura qualquer payload JSON"""
    try:
        payload = await request.json()
        logger.info(f"=== DEBUG PAYLOAD BRUTO ===")
        logger.info(f"Payload completo: {payload}")
        logger.info(f"Tipo do payload: {type(payload)}")
        logger.info(f"Chaves do payload: {list(payload.keys()) if isinstance(payload, dict) else 'N/A'}")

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
async def handle_zapi_webhook(payload: ZApiWebhookPayload):
    logger.info(f"Webhook recebido de {payload.phone}. Implementando debounce de 20 segundos...")
    logger.info(f"Payload completo recebido: {payload.dict(by_alias=True)}")

    # Importa tarefas aqui para evitar dependência circular
    from app.bot.tasks import accumulate_and_process_message_task

    # Dispara a tarefa Celery com debounce, passando o payload como um dicionário
    accumulate_and_process_message_task.delay(payload.dict(by_alias=True))

    return {"status": "queued", "detail": "Mensagem recebida e agendada para processamento com debounce."}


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