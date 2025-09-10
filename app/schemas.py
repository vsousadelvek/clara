# app/schemas.py
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any

class ZApiTextContent(BaseModel):
    """Estrutura do conteúdo de texto da Z-API"""
    message: Optional[str] = None

class ZApiWebhookPayload(BaseModel):
    """
    Define a estrutura de dados (schema) para os webhooks da Z-API.
    Baseado no formato real retornado pela Z-API.
    """
    phone: str
    message_type: str = Field(..., alias="type")
    text: Optional[ZApiTextContent] = None
    status: Optional[str] = None
    fromMe: Optional[bool] = None
    chatName: Optional[str] = None
    senderName: Optional[str] = None
    instanceId: Optional[str] = None
    messageId: Optional[str] = None

    # Para compatibilidade com formatos antigos
    file_url: Optional[str] = Field(None, alias="fileUrl")
    caption: Optional[str] = None