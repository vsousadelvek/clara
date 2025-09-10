# app/schemas.py
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any

class ZApiTextContent(BaseModel):
    """Estrutura do conteúdo de texto da Z-API"""
    message: Optional[str] = None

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

    # Para compatibilidade com formatos antigos e diferentes tipos
    file_url: Optional[str] = Field(None, alias="fileUrl")
    caption: Optional[str] = None

    # Campos adicionais que podem vir da Z-API
    message: Optional[str] = None  # Mensagem de texto direta
    audio: Optional[ZApiAudioContent] = None  # Dados de áudio estruturados
    image: Optional[Dict[str, Any]] = None  # Dados de imagem
    document: Optional[Dict[str, Any]] = None  # Dados de documento

    class Config:
        allow_population_by_field_name = True
        extra = "allow"  # Permite campos extras não definidos

    @property
    def audio_url(self) -> Optional[str]:
        """Propriedade para acessar facilmente a URL do áudio"""
        if self.audio and hasattr(self.audio, 'audioUrl'):
            return self.audio.audioUrl
        elif self.audio and isinstance(self.audio, dict):
            return self.audio.get('audioUrl')
        return None