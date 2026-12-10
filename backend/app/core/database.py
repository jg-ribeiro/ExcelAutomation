import logging
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, Session
from backend.app.core.config import DATABASE_URL
from backend.app.core.models import Base, Job

logger = logging.getLogger("ExcelAutomation")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},  # Necessário para SQLite multi-thread
    echo=False
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)


def get_db():
    """Dependency para injeção de sessão do banco no FastAPI."""
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Cria as tabelas caso não existam e faz seed da automação legada se estiver vazia."""
    logger.info("[DATABASE] Inicializando banco de dados SQLite...")
    Base.metadata.create_all(bind=engine)
    migrate_whatsapp_schema()

    with SessionLocal() as db:
        job_count = db.query(Job).count()
        if job_count == 0:
            logger.info("[DATABASE] Nenhum job encontrado. Fazendo seed da automação existente (Moagem 2026)...")
            seed_job = Job(
                name="Placar da Moagem 2026",
                file_path=r"\\usa9fs2\CPC_GI\02 - Agrícola\01 - Diário\2026\01 - Placar da Moagem\00 - Moagem - 2026.xlsm",
                macro_name="SalvarTodos",
                schedule_type="daily",
                schedule_value="03:00",
                is_active=True,
                query_timeout=300,
                lock_timeout=120
            )
            db.add(seed_job)
            db.commit()
            logger.info(f"[DATABASE] Job inicial '{seed_job.name}' cadastrado com sucesso (ID: {seed_job.id}).")
        else:
            logger.info(f"[DATABASE] Banco pronto. {job_count} job(s) cadastrado(s).")


def migrate_whatsapp_schema():
    """
    Migração idempotente do esquema de notificações WhatsApp.

    v1 (descontinuada): blocos e destinatários ligados direto ao job
        job_notification_items / job_notification_recipients
    v2 (atual): N mensagens por job, cada uma com seus destinatários e blocos
        job_notification_messages / job_notification_message_items / job_notification_message_recipients

    A configuração v1 de cada job vira a "Mensagem 1" e as tabelas antigas são removidas.
    Também adiciona as colunas message_id / message_name ao histórico de envios.
    """
    insp = inspect(engine)
    tables = set(insp.get_table_names())

    with engine.begin() as conn:
        if "notification_dispatches" in tables:
            cols = {c["name"] for c in insp.get_columns("notification_dispatches")}
            if "message_id" not in cols:
                conn.execute(text("ALTER TABLE notification_dispatches ADD COLUMN message_id INTEGER"))
            if "message_name" not in cols:
                conn.execute(text("ALTER TABLE notification_dispatches ADD COLUMN message_name VARCHAR(150)"))

        legacy_items = "job_notification_items" in tables
        legacy_recipients = "job_notification_recipients" in tables
        if not (legacy_items or legacy_recipients):
            return

        job_ids = set()
        if legacy_items:
            job_ids |= {r[0] for r in conn.execute(text("SELECT DISTINCT job_id FROM job_notification_items"))}
        if legacy_recipients:
            job_ids |= {r[0] for r in conn.execute(text("SELECT DISTINCT job_id FROM job_notification_recipients"))}

        for job_id in sorted(job_ids):
            msg_id = conn.execute(
                text("INSERT INTO job_notification_messages (job_id, position, name) VALUES (:j, 0, 'Mensagem 1')"),
                {"j": job_id},
            ).lastrowid
            if legacy_items:
                conn.execute(
                    text(
                        "INSERT INTO job_notification_message_items (message_id, position, item_type, content, caption) "
                        "SELECT :m, position, item_type, content, caption FROM job_notification_items WHERE job_id = :j"
                    ),
                    {"m": msg_id, "j": job_id},
                )
            if legacy_recipients:
                conn.execute(
                    text(
                        "INSERT INTO job_notification_message_recipients (message_id, contact_id) "
                        "SELECT :m, contact_id FROM job_notification_recipients WHERE job_id = :j"
                    ),
                    {"m": msg_id, "j": job_id},
                )

        if legacy_items:
            conn.execute(text("DROP TABLE job_notification_items"))
        if legacy_recipients:
            conn.execute(text("DROP TABLE job_notification_recipients"))

    logger.info(
        f"[DATABASE] Notificações WhatsApp migradas para o formato multi-mensagem "
        f"({len(job_ids)} job(s) convertido(s))."
    )
