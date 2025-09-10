# app/database.py

from sqlalchemy import create_engine, Column, Integer, String, DateTime, Text, Boolean, ForeignKey
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
from sqlalchemy.sql import func
from app.config import settings

# Configuração do SQLAlchemy
engine = create_engine(settings.DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# Modelos de dados
class Lead(Base):
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True, index=True)
    phone = Column(String(20), unique=True, index=True, nullable=False)
    name = Column(String(100), nullable=True)
    status = Column(String(20), default="NOVO")  # NOVO, EXISTENTE, QUALIFICADO, CONVERTIDO
    first_contact = Column(DateTime(timezone=True), server_default=func.now())
    last_contact = Column(DateTime(timezone=True), server_default=func.now())
    summary = Column(Text, nullable=True)  # Resumo automático do que o cliente quer
    interest_type = Column(String(50), nullable=True)  # Dermatológica, Estética, Cirúrgica
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Relacionamentos
    conversations = relationship("Conversation", back_populates="lead")

class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(Integer, primary_key=True, index=True)
    lead_id = Column(Integer, ForeignKey("leads.id"))
    message = Column(Text, nullable=False)
    is_from_user = Column(Boolean, default=True)  # True = usuário, False = bot
    timestamp = Column(DateTime(timezone=True), server_default=func.now())

    # Relacionamentos
    lead = relationship("Lead", back_populates="conversations")

# Função para obter sessão do banco
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Criar todas as tabelas
def create_tables():
    Base.metadata.create_all(bind=engine)
