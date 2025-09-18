# app/schemas.py
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any

class ZApiTextContent(BaseModel):
    """Estrutura do conteúdo de texto da Z-API"""
    message: Optional[str] = None
    delayTyping: Optional[int] = Field(None, ge=1, le=15, description="Delay em segundos para mostrar status 'Digitando...' (1-15 segundos)")

class ZApiAudioContent(BaseModel):
    """Estrutura do conteúdo de áudio da Z-API"""
    ptt: Optional[bool] = None
    seconds: Optional[int] = None
    audioUrl: Optional[str] = None
    mimeType: Optional[str] = None
    viewOnce: Optional[bool] = None

class ZApiWebhookPayload(BaseModel):
    """
    Define a estrutura de dados (schema) para os webhooks da Z-API.
    Schema flexível para aceitar diferentes formatos da Z-API.
    """
    # Campos obrigatórios mais básicos
    phone: Optional[str] = None
    message_type: Optional[str] = Field(None, alias="type")

    # Campos de texto
    text: Optional[ZApiTextContent] = None
    message: Optional[str] = None  # Mensagem de texto direta

    # Campos de status e metadata
    status: Optional[str] = None
    fromMe: Optional[bool] = None
    chatName: Optional[str] = None
    senderName: Optional[str] = None
    instanceId: Optional[str] = None
    messageId: Optional[str] = None

    # URLs de arquivos (múltiplos formatos possíveis)
    file_url: Optional[str] = Field(None, alias="fileUrl")
    fileUrl: Optional[str] = None  # Formato alternativo
    url: Optional[str] = None  # Outro formato possível
    downloadUrl: Optional[str] = None  # Outro formato

    # Campos de mídia
    caption: Optional[str] = None
    audio: Optional[ZApiAudioContent] = None
    image: Optional[Dict[str, Any]] = None
    document: Optional[Dict[str, Any]] = None

    # Campos extras que a Z-API pode enviar
    timestamp: Optional[int] = None
    chatId: Optional[str] = None
    isGroup: Optional[bool] = None
    isNewsletter: Optional[bool] = None

    class Config:
        allow_population_by_field_name = True
        extra = "allow"  # Permite campos extras não definidos

    def __init__(self, **data):
        # Se não tem phone mas tem chatId, usar chatId como phone
        if not data.get('phone') and data.get('chatId'):
            data['phone'] = data['chatId']

        # Se não tem message_type mas tem type, garantir que seja mapeado
        if not data.get('message_type') and not data.get('type'):
            data['type'] = 'unknown'

        super().__init__(**data)

    @property
    def audio_url(self) -> Optional[str]:
        """Propriedade para acessar facilmente a URL do áudio"""
        if self.audio and hasattr(self.audio, 'audioUrl'):
            return self.audio.audioUrl
        elif self.audio and isinstance(self.audio, dict):
            return self.audio.get('audioUrl')
        return None