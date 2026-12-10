import base64
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT_DIR))

import httpx
from fastapi.testclient import TestClient

from backend.app.core.database import SessionLocal, init_db
from backend.app.core.models import (
    ContactCreate,
    Job,
    JobNotificationConfig,
    JobNotificationMessage,
    JobNotificationMessageItem,
    JobNotificationMessageRecipient,
    NotificationDispatch,
    NotificationItemIn,
    User,
    WhatsAppContact,
    normalize_whatsapp_number,
)
from backend.app.core.ldap_auth import create_access_token
from backend.app.engine.notification_dispatcher import NotificationDispatcher, render_placeholders, format_duration
from backend.app.services.evolution_client import EvolutionClient, EvolutionError

TEST_JOB = "__teste_whatsapp_job__"
TEST_ADMIN = "__admin_whatsapp_teste__"


class FakeClient:
    """Cliente Evolution simulado que registra as chamadas em ordem."""

    def __init__(self, fail_on=None, configured=True):
        self.calls = []
        self.fail_on = fail_on or set()
        self.is_configured = configured

    def send_text(self, number, text):
        self.calls.append(("text", number, text))
        if "text" in self.fail_on:
            raise EvolutionError("falha simulada")

    def send_media(self, number, path, mediatype, caption=None):
        self.calls.append((mediatype, number, Path(path).name, caption))
        if mediatype in self.fail_on:
            raise EvolutionError("falha simulada")


class TestNormalization(unittest.TestCase):
    def test_person_number(self):
        self.assertEqual(normalize_whatsapp_number("person", "+55 (16) 99999-8888"), "5516999998888")
        self.assertEqual(normalize_whatsapp_number("person", "5516999998888@s.whatsapp.net"), "5516999998888")
        with self.assertRaises(ValueError):
            normalize_whatsapp_number("person", "123")
        with self.assertRaises(ValueError):
            normalize_whatsapp_number("person", "abc5516999998888")

    def test_group_jid(self):
        self.assertEqual(normalize_whatsapp_number("group", " 120363012345678901@g.us "), "120363012345678901@g.us")
        with self.assertRaises(ValueError):
            normalize_whatsapp_number("group", "120363012345678901")

    def test_contact_schema(self):
        c = ContactCreate(name=" Diretoria ", kind="person", number="+55 16 99999-8888")
        self.assertEqual(c.number, "5516999998888")
        self.assertEqual(c.name, "Diretoria")

    def test_item_extension_validation(self):
        NotificationItemIn(item_type="image", content=r"P:\x\grafico.PNG")
        for ok in (r"P:\x\rel.pdf", r"P:\x\planilha.xlsx", r"\\srv\share\Moagem 2026.xlsm", r"P:\x\dados.csv", "P:/x/pacote.zip"):
            NotificationItemIn(item_type="document", content=ok)
        with self.assertRaises(ValueError):
            NotificationItemIn(item_type="image", content=r"P:\x\rel.pdf")
        for bad in (r"P:\x\virus.exe", r"P:\x\script.PS1", r"P:\x\macro.vbs", r"P:\x\sem_extensao", r"P:\pasta.v2\arquivo"):
            with self.assertRaises(ValueError, msg=bad):
                NotificationItemIn(item_type="document", content=bad)
        with self.assertRaises(ValueError):
            NotificationItemIn(item_type="text", content="   ")


class TestPlaceholders(unittest.TestCase):
    def test_render(self):
        ctx = {"job_name": "Moagem", "finished_local": datetime(2026, 12, 10, 7, 5), "duration": 205}
        out = render_placeholders("{job} {data} {hora} {duracao} {outro}", ctx)
        self.assertEqual(out, "Moagem 10/12/2026 07:05 3m 25s {outro}")
        self.assertIsNone(render_placeholders(None, ctx))

    def test_format_duration(self):
        self.assertEqual(format_duration(None), "-")
        self.assertEqual(format_duration(42), "42s")
        self.assertEqual(format_duration(3725), "1h 02m")


class TestEvolutionClientPayload(unittest.TestCase):
    def test_send_media_payload(self):
        captured = {}

        def handler(request: httpx.Request):
            captured["url"] = str(request.url)
            captured["apikey"] = request.headers.get("apikey")
            captured["body"] = json.loads(request.content)
            return httpx.Response(201, json={"key": {"id": "abc"}})

        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "relatorio.pdf"
            pdf.write_bytes(b"%PDF-1.4 teste")
            client = EvolutionClient("http://evo:8080/", "inst", "tok", transport=httpx.MockTransport(handler))
            client.send_media("5516999998888", str(pdf), "document", "Legenda")

        self.assertEqual(captured["url"], "http://evo:8080/message/sendMedia/inst")
        self.assertEqual(captured["apikey"], "tok")
        body = captured["body"]
        self.assertEqual(body["mediatype"], "document")
        self.assertEqual(body["mimetype"], "application/pdf")
        self.assertEqual(body["fileName"], "relatorio.pdf")
        self.assertEqual(body["caption"], "Legenda")
        self.assertEqual(base64.b64decode(body["media"]), b"%PDF-1.4 teste")

    def test_document_mimetypes(self):
        with tempfile.TemporaryDirectory() as tmp:
            expected = {
                "a.xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12",
                "a.xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "a.CSV": "text/csv",
                "a.qualquercoisa": "application/octet-stream",
            }
            for name, mime in expected.items():
                f = Path(tmp) / name
                f.write_bytes(b"x")
                payload = EvolutionClient.build_media_payload("5516999998888", str(f), "document")
                self.assertEqual(payload["mimetype"], mime, name)
                self.assertEqual(payload["fileName"], name)

    def test_send_text_and_4xx_not_retried(self):
        calls = []

        def handler(request):
            calls.append(json.loads(request.content))
            return httpx.Response(400, json={"message": "number not exists"})

        client = EvolutionClient("http://evo", "inst", "tok", transport=httpx.MockTransport(handler), retries=3)
        with self.assertRaises(EvolutionError) as ctx:
            client.send_text("5516999998888", "oi")
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0], {"number": "5516999998888", "text": "oi"})

    def test_connection_state_and_groups(self):
        def handler(request):
            if "connectionState" in request.url.path:
                return httpx.Response(200, json={"instance": {"instanceName": "inst", "state": "open"}})
            return httpx.Response(200, json=[{"id": "1203@g.us", "subject": "Diretoria", "size": 5}])

        client = EvolutionClient("http://evo", "inst", "tok", transport=httpx.MockTransport(handler))
        self.assertEqual(client.connection_state(), "open")
        self.assertEqual(client.fetch_groups(), [{"id": "1203@g.us", "subject": "Diretoria", "size": 5}])


class DbTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.db = SessionLocal()
        self._cleanup()
        self.tmp = tempfile.TemporaryDirectory()
        self.job = Job(name=TEST_JOB, file_path=r"C:\nao\existe.xlsm", schedule_type="manual", schedule_value="-", is_active=False)
        self.db.add(self.job)
        self.c1 = WhatsAppContact(name="__Teste Pessoa__", kind="person", number="5500000000001")
        self.c2 = WhatsAppContact(name="__Teste Grupo__", kind="group", number="999000000000000001@g.us")
        self.db.add_all([self.c1, self.c2])
        self.db.commit()

    def tearDown(self):
        self._cleanup()
        self.db.close()
        self.tmp.cleanup()

    def _cleanup(self):
        job = self.db.query(Job).filter(Job.name == TEST_JOB).first()
        if job:
            self.db.delete(job)
        for c in self.db.query(WhatsAppContact).filter(WhatsAppContact.name.like("__Teste%")).all():
            self.db.delete(c)
        self.db.query(User).filter(User.username == TEST_ADMIN).delete()
        self.db.commit()

    def _file(self, name: str, age_seconds: int = 0) -> str:
        p = Path(self.tmp.name) / name
        p.write_bytes(b"conteudo")
        if age_seconds:
            t = time.time() - age_seconds
            os.utime(p, (t, t))
        return str(p)

    def _configure(self, items, enabled=True, contacts=None):
        """Atalho: uma única mensagem."""
        return self._configure_messages([(None, contacts if contacts is not None else [self.c1, self.c2], items)], enabled)[0]

    def _configure_messages(self, messages, enabled=True):
        """messages: lista de (nome, [contatos], [(tipo, conteudo, legenda)])"""
        self.db.add(JobNotificationConfig(job_id=self.job.id, is_enabled=enabled))
        created = []
        for pos, (name, contacts, items) in enumerate(messages):
            m = JobNotificationMessage(job_id=self.job.id, position=pos, name=name)
            m.recipients = [JobNotificationMessageRecipient(contact_id=c.id) for c in contacts]
            m.items = [
                JobNotificationMessageItem(position=i, item_type=t, content=content, caption=caption)
                for i, (t, content, caption) in enumerate(items)
            ]
            self.db.add(m)
            created.append(m)
        self.db.commit()
        return created


class TestDispatcher(DbTestCase):
    def _ctx(self, started_at=None):
        return {
            "job_name": TEST_JOB,
            "duration": 61,
            "started_at": started_at or datetime.utcnow() - timedelta(minutes=1),
            "finished_local": datetime(2026, 1, 2, 3, 4),
        }

    def test_sends_items_in_order_to_each_contact(self):
        img = self._file("grafico.png")
        pdf = self._file("rel.pdf")
        self._configure([
            ("text", "Atualizado {job} em {data}", None),
            ("image", img, "Gráfico {hora}"),
            ("document", pdf, None),
        ])
        fake = FakeClient()
        recs = NotificationDispatcher(lambda: fake, send_delay=0).process(self.job.id, 1, self._ctx())

        self.assertEqual(len(fake.calls), 6)
        # Contatos ordenados por nome: '__Teste Grupo__' antes de '__Teste Pessoa__'
        self.assertEqual(fake.calls[0], ("text", self.c2.number, f"Atualizado {TEST_JOB} em 02/01/2026"))
        self.assertEqual(fake.calls[1], ("image", self.c2.number, "grafico.png", "Gráfico 03:04"))
        self.assertEqual(fake.calls[2], ("document", self.c2.number, "rel.pdf", None))
        self.assertEqual(fake.calls[3][1], self.c1.number)
        self.assertEqual([r.status for r in recs], ["sent", "sent"])
        self.assertEqual(self.db.query(NotificationDispatch).filter(NotificationDispatch.job_id == self.job.id).count(), 2)

    def test_missing_file_is_skipped_and_marked_partial(self):
        self._configure([("text", "oi", None), ("document", str(Path(self.tmp.name) / "nao_existe.pdf"), None)], contacts=[self.c1])
        fake = FakeClient()
        recs = NotificationDispatcher(lambda: fake, send_delay=0).process(self.job.id, 1, self._ctx())
        self.assertEqual(fake.calls, [("text", self.c1.number, "oi")])
        self.assertEqual(recs[0].status, "partial")
        self.assertIn("não encontrado", recs[0].detail)

    def test_stale_file_sent_with_warning(self):
        img = self._file("antigo.png", age_seconds=3600)
        self._configure([("image", img, None)], contacts=[self.c1])
        fake = FakeClient()
        recs = NotificationDispatcher(lambda: fake, send_delay=0).process(self.job.id, 1, self._ctx())
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(recs[0].status, "sent")
        self.assertIn("não foi atualizado nesta execução", recs[0].detail)

    def test_send_error_marks_failed(self):
        self._configure([("text", "oi", None)], contacts=[self.c1])
        fake = FakeClient(fail_on={"text"})
        recs = NotificationDispatcher(lambda: fake, send_delay=0).process(self.job.id, 1, self._ctx())
        self.assertEqual(recs[0].status, "failed")
        self.assertIn("falha simulada", recs[0].detail)

    def test_disabled_sends_nothing_but_test_sends(self):
        self._configure([("text", "oi", None)], enabled=False, contacts=[self.c1])
        fake = FakeClient()
        d = NotificationDispatcher(lambda: fake, send_delay=0)
        self.assertEqual(d.process(self.job.id, 1, self._ctx()), [])
        self.assertEqual(fake.calls, [])
        d.process(self.job.id, None, self._ctx(), is_test=True)
        self.assertEqual(len(fake.calls), 1)

    def test_inactive_contact_ignored(self):
        self.c2.is_active = False
        self.db.commit()
        self._configure([("text", "oi", None)])
        fake = FakeClient()
        NotificationDispatcher(lambda: fake, send_delay=0).process(self.job.id, 1, self._ctx())
        self.assertEqual([c[1] for c in fake.calls], [self.c1.number])

    def test_each_message_goes_only_to_its_recipients(self):
        pdf_a = self._file("fazenda_a.pdf")
        pdf_b = self._file("fazenda_b.pdf")
        m1, m2 = self._configure_messages([
            ("Fazenda A", [self.c1], [("text", "Relatório A", None), ("document", pdf_a, None)]),
            ("Fazenda B", [self.c2], [("document", pdf_b, "B {data}")]),
        ])
        fake = FakeClient()
        recs = NotificationDispatcher(lambda: fake, send_delay=0).process(self.job.id, 1, self._ctx())
        self.assertEqual(fake.calls, [
            ("text", self.c1.number, "Relatório A"),
            ("document", self.c1.number, "fazenda_a.pdf", None),
            ("document", self.c2.number, "fazenda_b.pdf", "B 02/01/2026"),
        ])
        self.assertEqual([(r.message_name, r.contact_name, r.status) for r in recs], [
            ("Fazenda A", self.c1.name, "sent"),
            ("Fazenda B", self.c2.name, "sent"),
        ])
        self.assertEqual(recs[0].message_id, m1.id)

    def test_test_single_message(self):
        m1, m2 = self._configure_messages([
            ("A", [self.c1], [("text", "msg A", None)]),
            ("B", [self.c2], [("text", "msg B", None)]),
        ], enabled=False)
        fake = FakeClient()
        NotificationDispatcher(lambda: fake, send_delay=0).process(self.job.id, None, self._ctx(), is_test=True, message_id=m2.id)
        self.assertEqual(fake.calls, [("text", self.c2.number, "msg B")])

    def test_job_delete_cascades(self):
        msg = self._configure([("text", "oi", None)])
        msg_id = msg.id
        NotificationDispatcher(lambda: FakeClient(), send_delay=0).process(self.job.id, 1, self._ctx())
        job_id = self.job.id
        self.db.delete(self.job)
        self.db.commit()
        for model in (JobNotificationConfig, JobNotificationMessage, NotificationDispatch):
            self.assertEqual(self.db.query(model).filter(model.job_id == job_id).count(), 0, model.__name__)
        for model in (JobNotificationMessageItem, JobNotificationMessageRecipient):
            self.assertEqual(self.db.query(model).filter(model.message_id == msg_id).count(), 0, model.__name__)


class TestWorkerHook(DbTestCase):
    def _run_worker_once(self, result):
        from backend.app.engine.worker_queue import WorkerQueue

        wq = WorkerQueue()
        wq.enqueue_job(self.job.id, trigger_type="manual")
        wq._queue.put(None)
        with patch("backend.app.engine.worker_queue.execute_job", return_value=result), \
             patch("backend.app.engine.worker_queue.ConflictDetector.evaluate_job"), \
             patch("backend.app.engine.worker_queue.notification_dispatcher") as disp:
            wq._worker_loop()
        return disp

    def test_only_success_triggers_notification(self):
        base = {"duration": 10.0, "pid": None, "error": None, "log_snippet": ""}
        disp = self._run_worker_once({**base, "success": False, "status": "failed"})
        disp.enqueue.assert_not_called()
        disp = self._run_worker_once({**base, "success": True, "status": "success"})
        disp.enqueue.assert_called_once()
        self.assertEqual(disp.enqueue.call_args[0][0], self.job.id)


class TestRoutes(DbTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from backend.app.main import app
        cls.client = TestClient(app)

    def setUp(self):
        super().setUp()
        admin = User(username=TEST_ADMIN, display_name="Admin WA", role="ADMIN", is_active=True)
        self.db.add(admin)
        self.db.commit()
        token = create_access_token({"sub": TEST_ADMIN, "role": "ADMIN"})
        self.h = {"Authorization": f"Bearer {token}"}

    def test_requires_auth(self):
        self.assertIn(self.client.get("/api/whatsapp/contacts").status_code, (401, 403))

    def test_contact_crud_and_notification_save(self):
        r = self.client.post("/api/whatsapp/contacts", headers=self.h, json={"name": "__Teste Novo__", "kind": "person", "number": "+55 00 00000-0009"})
        self.assertEqual(r.status_code, 200, r.text)
        cid = r.json()["id"]
        self.assertEqual(r.json()["number"], "5500000000009")

        dup = self.client.post("/api/whatsapp/contacts", headers=self.h, json={"name": "__Teste Dup__", "kind": "person", "number": "5500000000009"})
        self.assertEqual(dup.status_code, 400)

        bad = self.client.post("/api/whatsapp/contacts", headers=self.h, json={"name": "__Teste Bad__", "kind": "group", "number": "123"})
        self.assertEqual(bad.status_code, 422)

        url = f"/api/whatsapp/jobs/{self.job.id}/notification"
        # Ativar sem mensagens deve falhar
        r = self.client.put(url, headers=self.h, json={"is_enabled": True, "messages": []})
        self.assertEqual(r.status_code, 400)
        # Mensagem sem destinatário deve falhar, citando a mensagem
        r = self.client.put(url, headers=self.h, json={"is_enabled": False, "messages": [
            {"name": "Diretoria", "contact_ids": [], "items": [{"item_type": "text", "content": "oi"}]}
        ]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Diretoria", r.json()["detail"])
        # Mensagem sem blocos deve falhar
        r = self.client.put(url, headers=self.h, json={"is_enabled": False, "messages": [
            {"name": None, "contact_ids": [cid], "items": []}
        ]})
        self.assertEqual(r.status_code, 400)

        payload = {
            "is_enabled": True,
            "messages": [
                {"name": " Fazenda A ", "contact_ids": [cid, self.c1.id], "items": [
                    {"item_type": "text", "content": "Olá {job}"},
                    {"item_type": "document", "content": r"P:\a.pdf", "caption": "Relatório A"},
                ]},
                {"name": "", "contact_ids": [self.c2.id], "items": [
                    {"item_type": "image", "content": r"P:\b.png"},
                ]},
            ],
        }
        r = self.client.put(url, headers=self.h, json=payload)
        self.assertEqual(r.status_code, 200, r.text)
        body = self.client.get(url, headers=self.h).json()
        self.assertTrue(body["is_enabled"])
        self.assertEqual(len(body["messages"]), 2)
        m1, m2 = body["messages"]
        self.assertEqual(m1["name"], "Fazenda A")
        self.assertIsNone(m2["name"])
        self.assertEqual(sorted(m1["contact_ids"]), sorted([cid, self.c1.id]))
        self.assertEqual(m2["contact_ids"], [self.c2.id])
        self.assertEqual([i["item_type"] for i in m1["items"]], ["text", "document"])

        # Teste de mensagem específica é enfileirado com o message_id
        with patch("backend.app.api.routes_whatsapp.EvolutionClient") as ec, \
             patch("backend.app.api.routes_whatsapp.notification_dispatcher") as disp:
            ec.return_value.is_configured = True
            r = self.client.post(f"{url}/test?message_id={m2['id']}", headers=self.h)
            self.assertEqual(r.status_code, 200, r.text)
            disp.enqueue_test.assert_called_once_with(self.job.id, TEST_JOB, message_id=m2["id"])
            self.assertEqual(self.client.post(f"{url}/test?message_id=999999", headers=self.h).status_code, 404)

        # Excluir contato remove o vínculo apenas da mensagem dele
        self.assertEqual(self.client.delete(f"/api/whatsapp/contacts/{cid}", headers=self.h).status_code, 200)
        body = self.client.get(url, headers=self.h).json()
        self.assertEqual(body["messages"][0]["contact_ids"], [self.c1.id])

        # Salvar de novo substitui (não acumula) as mensagens
        payload["messages"] = payload["messages"][1:]
        self.client.put(url, headers=self.h, json=payload)
        self.assertEqual(self.db.query(JobNotificationMessage).filter(JobNotificationMessage.job_id == self.job.id).count(), 1)

    def test_validate_paths(self):
        f = self._file("ok.png")
        r = self.client.post("/api/whatsapp/validate-paths", headers=self.h, json={"paths": [f, f + ".nao"]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([p["exists"] for p in r.json()], [True, False])


class TestLegacyMigration(unittest.TestCase):
    """Converte o formato v1 (blocos/destinatários por job) em 'Mensagem 1'."""

    def test_migrates_v1_tables(self):
        from sqlalchemy import create_engine, inspect, text
        import backend.app.core.database as database
        from backend.app.core.models import Base

        with tempfile.TemporaryDirectory() as tmp:
            eng = create_engine(f"sqlite:///{Path(tmp) / 'legacy.db'}")
            Base.metadata.create_all(eng)
            with eng.begin() as conn:
                conn.execute(text("DROP TABLE notification_dispatches"))
                conn.execute(text(
                    "CREATE TABLE notification_dispatches (id INTEGER PRIMARY KEY, job_id INTEGER, execution_id INTEGER, "
                    "contact_id INTEGER, contact_name VARCHAR(150), status VARCHAR(20), detail TEXT, created_at DATETIME)"
                ))
                conn.execute(text("CREATE TABLE job_notification_items (id INTEGER PRIMARY KEY, job_id INTEGER, position INTEGER, item_type VARCHAR(20), content TEXT, caption TEXT)"))
                conn.execute(text("CREATE TABLE job_notification_recipients (id INTEGER PRIMARY KEY, job_id INTEGER, contact_id INTEGER)"))
                conn.execute(text("INSERT INTO jobs (id, name, file_path, schedule_type, schedule_value) VALUES (7, 'J', 'x', 'manual', '-')"))
                conn.execute(text("INSERT INTO whatsapp_contacts (id, name, kind, number) VALUES (3, 'C', 'person', '5500000000003')"))
                conn.execute(text("INSERT INTO job_notification_items (job_id, position, item_type, content, caption) VALUES (7, 0, 'text', 'oi', NULL), (7, 1, 'document', 'P:/a.pdf', 'leg')"))
                conn.execute(text("INSERT INTO job_notification_recipients (job_id, contact_id) VALUES (7, 3)"))

            with patch.object(database, "engine", eng):
                database.migrate_whatsapp_schema()
                database.migrate_whatsapp_schema()  # idempotente

            insp = inspect(eng)
            tables = set(insp.get_table_names())
            self.assertNotIn("job_notification_items", tables)
            self.assertNotIn("job_notification_recipients", tables)
            self.assertIn("message_name", {c["name"] for c in insp.get_columns("notification_dispatches")})
            with eng.connect() as conn:
                msgs = conn.execute(text("SELECT id, job_id, name FROM job_notification_messages")).all()
                self.assertEqual(len(msgs), 1)
                self.assertEqual(msgs[0][1:], (7, "Mensagem 1"))
                items = conn.execute(text("SELECT item_type, content, caption FROM job_notification_message_items ORDER BY position")).all()
                self.assertEqual([tuple(i) for i in items], [("text", "oi", None), ("document", "P:/a.pdf", "leg")])
                rec = conn.execute(text("SELECT message_id, contact_id FROM job_notification_message_recipients")).all()
                self.assertEqual([tuple(r) for r in rec], [(msgs[0][0], 3)])
            eng.dispose()


if __name__ == "__main__":
    unittest.main()
