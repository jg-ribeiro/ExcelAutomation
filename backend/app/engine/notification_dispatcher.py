"""
Dispatcher de notificações WhatsApp.

Roda em thread própria (separada da fila do Excel) para que o envio de mensagens
nunca atrase a próxima atualização de planilha.
"""
from datetime import datetime, timezone
import logging
import queue
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from backend.app.core import config
from backend.app.core.database import SessionLocal
from backend.app.core.models import (
    Job,
    JobNotificationConfig,
    JobNotificationMessage,
    JobNotificationMessageItem,
    NotificationDispatch,
    WhatsAppContact,
)
from backend.app.services.evolution_client import EvolutionClient

logger = logging.getLogger("ExcelAutomation")

PLACEHOLDERS_HELP = {
    "{job}": "Nome do job",
    "{data}": "Data da conclusão (dd/mm/aaaa)",
    "{hora}": "Hora da conclusão (HH:MM)",
    "{duracao}": "Duração da execução",
}


def format_duration(seconds: Optional[float]) -> str:
    if seconds is None:
        return "-"
    total = int(round(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def render_placeholders(text: Optional[str], context: Dict[str, Any]) -> Optional[str]:
    """Substitui apenas os placeholders conhecidos (chaves livres no texto são preservadas)."""
    if text is None:
        return None
    finished_local: datetime = context.get("finished_local") or datetime.now()
    values = {
        "{job}": str(context.get("job_name") or ""),
        "{data}": finished_local.strftime("%d/%m/%Y"),
        "{hora}": finished_local.strftime("%H:%M"),
        "{duracao}": format_duration(context.get("duration")),
    }
    for key, val in values.items():
        text = text.replace(key, val)
    return text


def _utc_to_timestamp(dt: Optional[datetime]) -> Optional[float]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


class NotificationDispatcher:
    def __init__(
        self,
        client_factory: Callable[[], EvolutionClient] = EvolutionClient,
        send_delay: Optional[float] = None,
    ):
        self._client_factory = client_factory
        self._send_delay = config.EVO_SEND_DELAY_SECONDS if send_delay is None else send_delay
        self._queue: queue.Queue = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

    # ------------------------------------------------------------------
    # Ciclo de vida
    # ------------------------------------------------------------------
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="WhatsAppDispatcherThread")
        self._thread.start()
        state = "habilitada" if config.WHATSAPP_ENABLED else "DESABILITADA (variáveis EVO_API_* ausentes)"
        logger.info(f"[WHATSAPP] Dispatcher de notificações iniciado. Integração {state}.")

    def stop(self):
        self._stop_event.set()
        self._queue.put(None)
        if self._thread:
            self._thread.join(timeout=5)

    def _loop(self):
        while not self._stop_event.is_set():
            try:
                task = self._queue.get(timeout=1.0)
            except queue.Empty:
                continue
            if task is None:
                break
            try:
                self.process(**task)
            except Exception as e:
                logger.error(f"[WHATSAPP] Erro inesperado ao processar notificação do job #{task.get('job_id')}: {e}", exc_info=True)
            finally:
                self._queue.task_done()

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------
    def enqueue(
        self,
        job_id: int,
        execution_id: Optional[int],
        context: Dict[str, Any],
        is_test: bool = False,
        message_id: Optional[int] = None,
    ):
        self._queue.put({
            "job_id": job_id,
            "execution_id": execution_id,
            "context": context,
            "is_test": is_test,
            "message_id": message_id,
        })

    def enqueue_test(self, job_id: int, job_name: str, message_id: Optional[int] = None):
        """Envio de teste (sem executar o Excel). message_id=None testa todas as mensagens do job."""
        self.enqueue(
            job_id,
            None,
            {"job_name": job_name, "finished_local": datetime.now(), "duration": None, "started_at": None},
            is_test=True,
            message_id=message_id,
        )

    # ------------------------------------------------------------------
    # Processamento (síncrono, testável)
    # ------------------------------------------------------------------
    def process(
        self,
        job_id: int,
        execution_id: Optional[int],
        context: Dict[str, Any],
        is_test: bool = False,
        message_id: Optional[int] = None,
    ) -> List[NotificationDispatch]:
        with SessionLocal() as db:
            job = db.query(Job).filter(Job.id == job_id).first()
            if not job:
                return []
            context.setdefault("job_name", job.name)

            cfg = db.query(JobNotificationConfig).filter(JobNotificationConfig.job_id == job_id).first()
            if not is_test and (cfg is None or not cfg.is_enabled):
                return []

            query = db.query(JobNotificationMessage).filter(JobNotificationMessage.job_id == job_id)
            if message_id is not None:
                query = query.filter(JobNotificationMessage.id == message_id)
            messages = query.order_by(JobNotificationMessage.position.asc(), JobNotificationMessage.id.asc()).all()

            job_prefix = f"[WHATSAPP] Job #{job_id} ('{job.name}')" + (" [TESTE]" if is_test else "")
            if not messages:
                logger.info(f"{job_prefix}: nenhuma mensagem configurada. Nada a enviar.")
                return []

            client = self._client_factory()
            records: List[NotificationDispatch] = []
            first_send = True

            for msg_idx, message in enumerate(messages, start=1):
                msg_name = message.name or f"Mensagem {msg_idx}"
                prefix = f"{job_prefix} [{msg_name}]"
                items = list(message.items)
                contacts = sorted(
                    (r.contact for r in message.recipients if r.contact and r.contact.is_active),
                    key=lambda c: c.name.lower(),
                )
                if not items or not contacts:
                    logger.info(f"{prefix}: sem blocos ou destinatários ativos. Mensagem ignorada.")
                    continue

                def record(contact: WhatsAppContact, status: str, detail: List[str]) -> NotificationDispatch:
                    return NotificationDispatch(
                        job_id=job_id,
                        execution_id=execution_id,
                        message_id=message.id,
                        message_name=msg_name,
                        contact_id=contact.id,
                        contact_name=contact.name,
                        status=status,
                        detail="\n".join(detail) if detail else None,
                        created_at=datetime.utcnow(),
                    )

                prepared, warnings = self._prepare_items(items, context)

                if not client.is_configured:
                    msg = "Evolution API não configurada (EVO_API_URL, EVO_API_INSTANCE, EVO_API_TOKEN)."
                    logger.warning(f"{prefix}: {msg}")
                    records.extend(record(c, "skipped", [msg]) for c in contacts)
                    continue

                if not prepared:
                    logger.warning(f"{prefix}: nenhum bloco válido para envio. " + " | ".join(warnings))
                    records.extend(record(c, "skipped", warnings) for c in contacts)
                    continue

                logger.info(f"{prefix}: enviando {len(prepared)} bloco(s) para {len(contacts)} destinatário(s)...")
                for contact in contacts:
                    errors: List[str] = []
                    sent = 0
                    for item in prepared:
                        if not first_send and self._send_delay > 0:
                            time.sleep(self._send_delay)
                        first_send = False
                        try:
                            if item["type"] == "text":
                                client.send_text(contact.number, item["text"])
                            else:
                                client.send_media(contact.number, item["path"], item["type"], item.get("caption"))
                            sent += 1
                        except Exception as e:
                            errors.append(f"{item['label']}: {e}")

                    if errors:
                        status = "partial" if sent else "failed"
                    else:
                        status = "partial" if len(prepared) < len(items) else "sent"

                    log_line = f"{prefix} -> {contact.name} ({contact.number}): {status.upper()} ({sent}/{len(prepared)} bloco(s))"
                    if errors:
                        logger.error(log_line + " | " + " | ".join(errors))
                    elif status != "sent":
                        logger.warning(log_line)
                    else:
                        logger.info(log_line)
                    records.append(record(contact, status, warnings + errors))

                for w in warnings:
                    logger.warning(f"{prefix}: {w}")

            db.add_all(records)
            db.commit()
            return records

    # ------------------------------------------------------------------
    # Auxiliares
    # ------------------------------------------------------------------
    @staticmethod
    def _prepare_items(items: List[JobNotificationMessageItem], context: Dict[str, Any]):
        started_ts = _utc_to_timestamp(context.get("started_at"))
        prepared: List[Dict[str, Any]] = []
        warnings: List[str] = []

        for idx, item in enumerate(items, start=1):
            if item.item_type == "text":
                text = render_placeholders(item.content, context)
                if text and text.strip():
                    prepared.append({"type": "text", "text": text, "label": f"Bloco {idx} (texto)"})
                continue

            label = f"Bloco {idx} ({'imagem' if item.item_type == 'image' else 'documento'})"
            path = Path(item.content)
            try:
                if not path.is_file():
                    warnings.append(f"{label}: arquivo não encontrado, bloco ignorado: {item.content}")
                    continue
                mtime = path.stat().st_mtime
            except OSError as e:
                warnings.append(f"{label}: arquivo inacessível ({e}), bloco ignorado: {item.content}")
                continue

            # Tolerância de 5s para diferenças de relógio entre VM e servidor de arquivos
            if started_ts is not None and mtime < started_ts - 5:
                modified = datetime.fromtimestamp(mtime).strftime("%d/%m/%Y %H:%M")
                warnings.append(
                    f"{label}: arquivo não foi atualizado nesta execução (última modificação {modified}); "
                    f"enviado mesmo assim. Verifique se o caminho corresponde ao salvo pela macro: {item.content}"
                )

            prepared.append({
                "type": item.item_type,
                "path": str(path),
                "caption": render_placeholders(item.caption, context),
                "label": label,
            })

        return prepared, warnings


notification_dispatcher = NotificationDispatcher()
