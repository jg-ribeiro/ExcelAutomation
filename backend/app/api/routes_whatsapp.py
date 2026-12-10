from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import ValidationError
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.ldap_auth import require_admin
from backend.app.core.models import (
    ContactCreate,
    ContactOut,
    ContactUpdate,
    Job,
    JobNotificationConfig,
    JobNotificationIn,
    JobNotificationMessage,
    JobNotificationMessageItem,
    JobNotificationMessageRecipient,
    JobNotificationOut,
    NotificationDispatch,
    NotificationDispatchOut,
    NotificationItemOut,
    NotificationMessageOut,
    PathCheckIn,
    PathCheckOut,
    User,
    WhatsAppContact,
    WhatsAppStatusOut,
    normalize_whatsapp_number,
)
from backend.app.engine.notification_dispatcher import notification_dispatcher, PLACEHOLDERS_HELP
from backend.app.services.evolution_client import EvolutionClient, EvolutionError

router = APIRouter(prefix="/api/whatsapp", tags=["WhatsApp (Evolution API)"])


# ----------------------------------------------------------------------
# Status e grupos da instância
# ----------------------------------------------------------------------
@router.get("/status", response_model=WhatsAppStatusOut)
def whatsapp_status(admin: User = Depends(require_admin)):
    client = EvolutionClient(retries=1)
    if not client.is_configured:
        return WhatsAppStatusOut(enabled=False, error="Variáveis EVO_API_URL, EVO_API_INSTANCE e EVO_API_TOKEN não configuradas no .env.")

    out = WhatsAppStatusOut(enabled=True, api_url=client.base_url, instance=client.instance)
    try:
        out.api_version = client.get_info().get("version")
        out.connection_state = client.connection_state()
    except EvolutionError as e:
        out.error = str(e)
    return out


@router.get("/groups")
def list_instance_groups(admin: User = Depends(require_admin)):
    client = EvolutionClient(retries=1)
    try:
        return client.fetch_groups()
    except EvolutionError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.get("/placeholders")
def list_placeholders(admin: User = Depends(require_admin)):
    return PLACEHOLDERS_HELP


# ----------------------------------------------------------------------
# Agenda de contatos
# ----------------------------------------------------------------------
@router.get("/contacts", response_model=List[ContactOut])
def list_contacts(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    return [ContactOut.model_validate(c) for c in db.query(WhatsAppContact).order_by(WhatsAppContact.name.asc()).all()]


@router.post("/contacts", response_model=ContactOut)
def create_contact(payload: ContactCreate, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    if db.query(WhatsAppContact).filter(WhatsAppContact.number == payload.number).first():
        raise HTTPException(status_code=400, detail=f"Já existe um contato cadastrado com o número/ID '{payload.number}'.")
    contact = WhatsAppContact(**payload.model_dump(), created_at=datetime.utcnow())
    db.add(contact)
    db.commit()
    db.refresh(contact)
    return ContactOut.model_validate(contact)


@router.put("/contacts/{contact_id}", response_model=ContactOut)
def update_contact(
    contact_id: int,
    payload: ContactUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    contact = db.query(WhatsAppContact).filter(WhatsAppContact.id == contact_id).first()
    if not contact:
        raise HTTPException(status_code=404, detail="Contato não encontrado.")

    data = payload.model_dump(exclude_unset=True)
    kind = data.get("kind", contact.kind)
    number = data.get("number", contact.number)
    if "kind" in data or "number" in data:
        try:
            number = normalize_whatsapp_number(kind, number)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        dup = (
            db.query(WhatsAppContact)
            .filter(WhatsAppContact.number == number, WhatsAppContact.id != contact_id)
            .first()
        )
        if dup:
            raise HTTPException(status_code=400, detail=f"O número/ID '{number}' já pertence ao contato '{dup.name}'.")
        contact.kind = kind
        contact.number = number
    if data.get("name") is not None:
        contact.name = data["name"].strip()
    if data.get("is_active") is not None:
        contact.is_active = data["is_active"]

    db.commit()
    db.refresh(contact)
    return ContactOut.model_validate(contact)


@router.delete("/contacts/{contact_id}")
def delete_contact(contact_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    contact = db.query(WhatsAppContact).filter(WhatsAppContact.id == contact_id).first()
    if not contact:
        raise HTTPException(status_code=404, detail="Contato não encontrado.")
    name = contact.name
    db.delete(contact)
    db.commit()
    return {"success": True, "message": f"Contato '{name}' removido."}


# ----------------------------------------------------------------------
# Configuração de notificação por job
# ----------------------------------------------------------------------
def _get_job_or_404(db: Session, job_id: int) -> Job:
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job não encontrado.")
    return job


def _notification_out(db: Session, job: Job) -> JobNotificationOut:
    cfg = db.query(JobNotificationConfig).filter(JobNotificationConfig.job_id == job.id).first()
    messages = (
        db.query(JobNotificationMessage)
        .filter(JobNotificationMessage.job_id == job.id)
        .order_by(JobNotificationMessage.position.asc(), JobNotificationMessage.id.asc())
        .all()
    )
    return JobNotificationOut(
        job_id=job.id,
        job_name=job.name,
        is_enabled=bool(cfg.is_enabled) if cfg else False,
        messages=[
            NotificationMessageOut(
                id=m.id,
                position=m.position,
                name=m.name,
                contact_ids=[r.contact_id for r in m.recipients],
                items=[NotificationItemOut.model_validate(i) for i in m.items],
            )
            for m in messages
        ],
    )


@router.get("/jobs/{job_id}/notification", response_model=JobNotificationOut)
def get_job_notification(job_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    return _notification_out(db, _get_job_or_404(db, job_id))


@router.put("/jobs/{job_id}/notification", response_model=JobNotificationOut)
def save_job_notification(
    job_id: int,
    payload: JobNotificationIn,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Substitui todas as mensagens do job (cada uma com seus destinatários e blocos)."""
    job = _get_job_or_404(db, job_id)

    if payload.is_enabled and not payload.messages:
        raise HTTPException(status_code=400, detail="Para ativar a notificação adicione ao menos uma mensagem.")

    all_ids = {cid for m in payload.messages for cid in m.contact_ids}
    if all_ids:
        found = {c.id for c in db.query(WhatsAppContact).filter(WhatsAppContact.id.in_(all_ids)).all()}
        missing = sorted(all_ids - found)
        if missing:
            raise HTTPException(status_code=400, detail=f"Contato(s) inexistente(s): {missing}")

    for idx, m in enumerate(payload.messages, start=1):
        label = f"Mensagem {idx}" + (f" ('{m.name.strip()}')" if m.name and m.name.strip() else "")
        if not m.contact_ids:
            raise HTTPException(status_code=400, detail=f"{label}: selecione ao menos um destinatário.")
        if not m.items:
            raise HTTPException(status_code=400, detail=f"{label}: adicione ao menos um bloco (texto, imagem ou documento).")

    cfg = db.query(JobNotificationConfig).filter(JobNotificationConfig.job_id == job.id).first()
    if not cfg:
        cfg = JobNotificationConfig(job_id=job.id)
        db.add(cfg)
    cfg.is_enabled = payload.is_enabled
    cfg.updated_at = datetime.utcnow()

    for old in db.query(JobNotificationMessage).filter(JobNotificationMessage.job_id == job.id).all():
        db.delete(old)  # cascade ORM remove blocos e destinatários
    db.flush()

    for pos, m in enumerate(payload.messages):
        message = JobNotificationMessage(
            job_id=job.id,
            position=pos,
            name=(m.name or "").strip() or None,
        )
        message.recipients = [
            JobNotificationMessageRecipient(contact_id=cid) for cid in dict.fromkeys(m.contact_ids)
        ]
        message.items = [
            JobNotificationMessageItem(position=i, item_type=it.item_type, content=it.content, caption=it.caption)
            for i, it in enumerate(m.items)
        ]
        db.add(message)

    db.commit()
    return _notification_out(db, job)


@router.post("/jobs/{job_id}/notification/test")
def test_job_notification(
    job_id: int,
    message_id: Optional[int] = Query(None, description="Testa apenas esta mensagem; vazio testa todas"),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    job = _get_job_or_404(db, job_id)
    client = EvolutionClient()
    if not client.is_configured:
        raise HTTPException(status_code=400, detail="Evolution API não configurada no .env (EVO_API_URL, EVO_API_INSTANCE, EVO_API_TOKEN).")

    query = db.query(JobNotificationMessage).filter(JobNotificationMessage.job_id == job.id)
    if message_id is not None:
        query = query.filter(JobNotificationMessage.id == message_id)
        if query.count() == 0:
            raise HTTPException(status_code=404, detail="Mensagem não encontrada neste job. Salve antes de testar.")
    elif query.count() == 0:
        raise HTTPException(status_code=400, detail="Salve ao menos uma mensagem antes de testar.")

    notification_dispatcher.enqueue_test(job.id, job.name, message_id=message_id)
    alvo = "da mensagem selecionada" if message_id is not None else "de todas as mensagens"
    return {"success": True, "message": f"Envio de teste {alvo} do job '{job.name}' colocado na fila. Acompanhe no histórico e nos logs."}


# ----------------------------------------------------------------------
# Utilitários
# ----------------------------------------------------------------------
@router.post("/validate-paths", response_model=List[PathCheckOut])
def validate_paths(payload: PathCheckIn, admin: User = Depends(require_admin)):
    out = []
    for raw in payload.paths:
        p = (raw or "").strip()
        if not p:
            continue
        try:
            path = Path(p)
            if path.is_file():
                st = path.stat()
                out.append(PathCheckOut(
                    path=p, exists=True, size_bytes=st.st_size, modified_at=datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
                ))
            else:
                out.append(PathCheckOut(path=p, exists=False, error="Arquivo não encontrado ou inacessível para a conta do serviço."))
        except OSError as e:
            out.append(PathCheckOut(path=p, exists=False, error=str(e)))
    return out


@router.get("/dispatches", response_model=List[NotificationDispatchOut])
def list_dispatches(
    job_id: Optional[int] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    query = db.query(NotificationDispatch, Job.name.label("job_name")).join(Job, NotificationDispatch.job_id == Job.id)
    if job_id is not None:
        query = query.filter(NotificationDispatch.job_id == job_id)
    rows = query.order_by(NotificationDispatch.id.desc()).limit(limit).all()
    out = []
    for d, job_name in rows:
        item = NotificationDispatchOut.model_validate(d)
        item.job_name = job_name
        out.append(item)
    return out
