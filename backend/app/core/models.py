from datetime import datetime, timezone
from typing import Annotated, Optional, List, Any
from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    Float,
    DateTime,
    Text,
    ForeignKey,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.orm import declarative_base, relationship
from pydantic import BaseModel, Field, PlainSerializer, model_validator
import re

Base = declarative_base()


# ==========================================
# MODELOS ORM (SQLAlchemy)
# ==========================================

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    username = Column(String(100), unique=True, nullable=False, index=True)
    display_name = Column(String(150), nullable=True)
    role = Column(String(50), nullable=False, default="OPERATOR")  # 'ADMIN' ou 'OPERATOR'
    is_active = Column(Boolean, default=True, index=True)
    last_login_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Job(Base):
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String(150), nullable=False, unique=True, index=True)
    file_path = Column(String(500), nullable=False)
    macro_name = Column(String(100), nullable=True, default="SalvarTodos")
    schedule_type = Column(String(50), nullable=False, default="daily")  # 'daily', 'interval', 'manual'
    schedule_value = Column(String(100), nullable=False, default="03:00")  # '03:00' ou '10m', '30m', '1h'
    is_active = Column(Boolean, default=True, index=True)
    pause_reason = Column(String(300), nullable=True)
    query_timeout = Column(Integer, default=300)
    lock_timeout = Column(Integer, default=120)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    executions = relationship("Execution", back_populates="job", cascade="all, delete-orphan", order_by="desc(Execution.id)")
    alerts = relationship("Alert", back_populates="job", cascade="all, delete-orphan", order_by="desc(Alert.id)")

    # Notificações WhatsApp
    notification_config = relationship("JobNotificationConfig", uselist=False, cascade="all, delete-orphan")
    notification_messages = relationship(
        "JobNotificationMessage", cascade="all, delete-orphan", order_by="JobNotificationMessage.position"
    )
    notification_dispatches = relationship("NotificationDispatch", cascade="all, delete-orphan")


class Execution(Base):
    __tablename__ = "executions"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(50), nullable=False, default="queued")  # queued, running, success, failed, timeout, lock_timeout, aborted
    trigger_type = Column(String(50), nullable=False, default="schedule")  # schedule, manual, retry
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    duration_seconds = Column(Float, nullable=True)
    excel_pid = Column(Integer, nullable=True)
    error_message = Column(Text, nullable=True)
    log_snippet = Column(Text, nullable=True)

    job = relationship("Job", back_populates="executions")


class Alert(Base):
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    alert_type = Column(String(50), nullable=False)  # overlap_risk, timeout_exceeded, consecutive_errors
    severity = Column(String(50), nullable=False, default="warning")  # warning, critical
    title = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)
    details_json = Column(Text, nullable=True)
    status = Column(String(50), nullable=False, default="pending")  # pending, acknowledged, auto_paused, resolved
    consecutive_count = Column(Integer, default=1)
    action_deadline = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    resolved_at = Column(DateTime, nullable=True)

    job = relationship("Job", back_populates="alerts")


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key = Column(String(100), primary_key=True)
    value = Column(String(500), nullable=False)
    description = Column(String(250), nullable=True)


class WhatsAppContact(Base):
    __tablename__ = "whatsapp_contacts"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String(150), nullable=False)
    kind = Column(String(20), nullable=False, default="person")  # 'person' ou 'group'
    number = Column(String(100), nullable=False, unique=True, index=True)  # dígitos ou JID '...@g.us'
    is_active = Column(Boolean, default=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    message_links = relationship("JobNotificationMessageRecipient", back_populates="contact", cascade="all, delete-orphan")


class JobNotificationConfig(Base):
    __tablename__ = "job_notification_configs"

    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    is_enabled = Column(Boolean, default=True, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class JobNotificationMessage(Base):
    """
    Uma mensagem de um job: conjunto ordenado de blocos enviado aos seus próprios destinatários.
    Um mesmo Excel pode gerar N arquivos para N públicos diferentes -> N mensagens.
    """
    __tablename__ = "job_notification_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    position = Column(Integer, nullable=False, default=0)
    name = Column(String(150), nullable=True)

    recipients = relationship("JobNotificationMessageRecipient", back_populates="message", cascade="all, delete-orphan")
    items = relationship(
        "JobNotificationMessageItem", cascade="all, delete-orphan", order_by="JobNotificationMessageItem.position"
    )


class JobNotificationMessageRecipient(Base):
    __tablename__ = "job_notification_message_recipients"
    __table_args__ = (UniqueConstraint("message_id", "contact_id", name="uq_message_contact"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    message_id = Column(Integer, ForeignKey("job_notification_messages.id", ondelete="CASCADE"), nullable=False, index=True)
    contact_id = Column(Integer, ForeignKey("whatsapp_contacts.id", ondelete="CASCADE"), nullable=False, index=True)

    message = relationship("JobNotificationMessage", back_populates="recipients")
    contact = relationship("WhatsAppContact", back_populates="message_links")


class JobNotificationMessageItem(Base):
    __tablename__ = "job_notification_message_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    message_id = Column(Integer, ForeignKey("job_notification_messages.id", ondelete="CASCADE"), nullable=False, index=True)
    position = Column(Integer, nullable=False, default=0)
    item_type = Column(String(20), nullable=False)  # 'text', 'image', 'document'
    content = Column(Text, nullable=False)  # texto da mensagem ou caminho do arquivo
    caption = Column(Text, nullable=True)


class NotificationDispatch(Base):
    __tablename__ = "notification_dispatches"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    execution_id = Column(Integer, nullable=True, index=True)  # None = envio de teste
    message_id = Column(Integer, nullable=True)  # sem FK: histórico sobrevive à edição das mensagens
    message_name = Column(String(150), nullable=True)
    contact_id = Column(Integer, nullable=True)
    contact_name = Column(String(150), nullable=True)
    status = Column(String(20), nullable=False)  # sent, partial, failed, skipped
    detail = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


# ==========================================
# SCHEMAS PYDANTIC (API DTOs)
# ==========================================

def _as_utc(value: datetime) -> datetime:
    """Datas do banco são gravadas com datetime.utcnow() (sem fuso): marca-as como UTC."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


# Serializa como ISO-8601 com fuso (ex: 2026-12-10T18:00:00+00:00), para o navegador converter ao horário local.
# Datas já com fuso (ex: próxima execução do APScheduler) são mantidas como estão.
UtcDateTime = Annotated[
    datetime,
    PlainSerializer(lambda v: _as_utc(v).isoformat(), return_type=str, when_used="json"),
]

class UserLogin(BaseModel):
    username: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=1)


class UserCreate(BaseModel):
    username: str = Field(..., min_length=2, max_length=100)
    display_name: Optional[str] = None
    role: str = Field("OPERATOR", pattern="^(ADMIN|OPERATOR)$")
    is_active: bool = True


class UserUpdate(BaseModel):
    display_name: Optional[str] = None
    role: Optional[str] = Field(None, pattern="^(ADMIN|OPERATOR)$")
    is_active: Optional[bool] = None


class UserOut(BaseModel):
    id: int
    username: str
    display_name: Optional[str]
    role: str
    is_active: bool
    last_login_at: Optional[UtcDateTime]

    class Config:
        from_attributes = True


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class JobCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=150)
    file_path: str = Field(..., min_length=3, max_length=500)
    macro_name: Optional[str] = "SalvarTodos"
    schedule_type: str = Field("daily", pattern="^(daily|interval|manual)$")
    schedule_value: str = Field("03:00")
    is_active: bool = True
    query_timeout: int = Field(300, ge=30, le=3600)
    lock_timeout: int = Field(120, ge=10, le=1800)


class JobUpdate(BaseModel):
    name: Optional[str] = None
    file_path: Optional[str] = None
    macro_name: Optional[str] = None
    schedule_type: Optional[str] = None
    schedule_value: Optional[str] = None
    is_active: Optional[bool] = None
    pause_reason: Optional[str] = None
    query_timeout: Optional[int] = None
    lock_timeout: Optional[int] = None


class JobOut(BaseModel):
    id: int
    name: str
    file_path: str
    macro_name: Optional[str]
    schedule_type: str
    schedule_value: str
    is_active: bool
    pause_reason: Optional[str]
    query_timeout: int
    lock_timeout: int
    created_at: Optional[UtcDateTime]
    updated_at: Optional[UtcDateTime]
    
    # Métricas calculadas para a UI
    avg_duration_seconds: Optional[float] = None
    last_status: Optional[str] = None
    last_run_at: Optional[UtcDateTime] = None
    next_run_at: Optional[UtcDateTime] = None
    has_conflict: bool = False
    conflict_message: Optional[str] = None
    duration_ratio: Optional[float] = None

    class Config:
        from_attributes = True


class ExecutionOut(BaseModel):
    id: int
    job_id: int
    job_name: Optional[str] = None
    status: str
    trigger_type: str
    started_at: Optional[UtcDateTime]
    finished_at: Optional[UtcDateTime]
    duration_seconds: Optional[float]
    excel_pid: Optional[int]
    error_message: Optional[str]
    log_snippet: Optional[str]

    class Config:
        from_attributes = True


class AlertOut(BaseModel):
    id: int
    job_id: int
    job_name: Optional[str] = None
    alert_type: str
    severity: str
    title: str
    message: str
    details_json: Optional[str]
    status: str
    consecutive_count: int
    action_deadline: Optional[UtcDateTime]
    created_at: UtcDateTime
    resolved_at: Optional[UtcDateTime]

    class Config:
        from_attributes = True


class SystemStatusOut(BaseModel):
    is_worker_running: bool
    current_job: Optional[dict] = None
    queue_length: int
    queued_jobs: List[dict] = []
    total_jobs: int
    active_jobs: int
    pending_alerts: int
    last_execution: Optional[ExecutionOut] = None
    server_time: str


# ==========================================
# SCHEMAS WHATSAPP (Evolution API)
# ==========================================

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp")
# Documentos: qualquer arquivo (PDF, Excel, Word, CSV, ZIP...), exceto executáveis/scripts
BLOCKED_DOCUMENT_EXTENSIONS = (
    ".exe", ".bat", ".cmd", ".com", ".msi", ".scr", ".dll", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".lnk",
)


def normalize_whatsapp_number(kind: str, raw: str) -> str:
    """
    Normaliza o identificador de destino do WhatsApp.
    - person: apenas dígitos com DDI (ex: 5516999999999), entre 10 e 15 dígitos.
    - group: JID completo terminado em '@g.us' (ex: 120363012345678901@g.us).
    Lança ValueError com mensagem amigável em caso de formato inválido.
    """
    value = (raw or "").strip()
    if kind == "group":
        value = value.replace(" ", "")
        if not re.fullmatch(r"[0-9]+(-[0-9]+)?@g\.us", value):
            raise ValueError("ID de grupo inválido. Use o JID completo do grupo, ex: 120363012345678901@g.us")
        return value
    if kind == "person":
        value = value.split("@", 1)[0]
        digits = re.sub(r"[\s+()\-.]", "", value)
        if not re.fullmatch(r"[0-9]{10,15}", digits):
            raise ValueError("Número inválido. Informe DDI + DDD + número, ex: 5516999999999")
        return digits
    raise ValueError("Tipo de contato inválido. Use 'person' ou 'group'.")


class ContactCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    kind: str = Field("person", pattern="^(person|group)$")
    number: str = Field(..., min_length=3, max_length=100)
    is_active: bool = True

    @model_validator(mode="after")
    def _normalize(self):
        self.name = self.name.strip()
        self.number = normalize_whatsapp_number(self.kind, self.number)
        return self


class ContactUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=150)
    kind: Optional[str] = Field(None, pattern="^(person|group)$")
    number: Optional[str] = Field(None, min_length=3, max_length=100)
    is_active: Optional[bool] = None


class ContactOut(BaseModel):
    id: int
    name: str
    kind: str
    number: str
    is_active: bool
    created_at: Optional[UtcDateTime]

    class Config:
        from_attributes = True


class NotificationItemIn(BaseModel):
    item_type: str = Field(..., pattern="^(text|image|document)$")
    content: str = Field(..., min_length=1)
    caption: Optional[str] = None

    @model_validator(mode="after")
    def _validate(self):
        self.content = self.content.strip() if self.item_type != "text" else self.content
        if not self.content.strip():
            raise ValueError("O conteúdo do bloco não pode ficar vazio.")
        lower = self.content.lower()
        if self.item_type == "image" and not lower.endswith(IMAGE_EXTENSIONS):
            raise ValueError(f"Imagem deve ter uma das extensões: {', '.join(IMAGE_EXTENSIONS)} ({self.content})")
        if self.item_type == "document":
            name = re.split(r"[\\/]", lower)[-1]
            if "." not in name.strip("."):
                raise ValueError(f"Informe o caminho completo do arquivo, com extensão ({self.content})")
            if lower.endswith(BLOCKED_DOCUMENT_EXTENSIONS):
                raise ValueError(f"Tipo de arquivo não permitido por segurança ({self.content})")
        if self.caption is not None and not self.caption.strip():
            self.caption = None
        return self


class NotificationItemOut(BaseModel):
    id: int
    position: int
    item_type: str
    content: str
    caption: Optional[str]

    class Config:
        from_attributes = True


class NotificationMessageIn(BaseModel):
    name: Optional[str] = Field(None, max_length=150)
    contact_ids: List[int] = []
    items: List[NotificationItemIn] = []


class NotificationMessageOut(BaseModel):
    id: int
    position: int
    name: Optional[str]
    contact_ids: List[int]
    items: List[NotificationItemOut]


class JobNotificationIn(BaseModel):
    is_enabled: bool = True
    messages: List[NotificationMessageIn] = []


class JobNotificationOut(BaseModel):
    job_id: int
    job_name: str
    is_enabled: bool
    messages: List[NotificationMessageOut]


class NotificationDispatchOut(BaseModel):
    id: int
    job_id: int
    job_name: Optional[str] = None
    execution_id: Optional[int]
    message_id: Optional[int] = None
    message_name: Optional[str] = None
    contact_id: Optional[int]
    contact_name: Optional[str]
    status: str
    detail: Optional[str]
    created_at: UtcDateTime

    class Config:
        from_attributes = True


class PathCheckIn(BaseModel):
    paths: List[str] = Field(..., max_length=50)


class PathCheckOut(BaseModel):
    path: str
    exists: bool
    size_bytes: Optional[int] = None
    modified_at: Optional[UtcDateTime] = None
    error: Optional[str] = None


class WhatsAppStatusOut(BaseModel):
    enabled: bool
    api_url: Optional[str] = None
    instance: Optional[str] = None
    api_version: Optional[str] = None
    connection_state: Optional[str] = None
    error: Optional[str] = None
