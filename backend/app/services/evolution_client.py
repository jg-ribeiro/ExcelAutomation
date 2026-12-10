"""
Cliente HTTP mínimo para a Evolution API v2 (WhatsApp).

Endpoints utilizados:
- GET  /                                         -> informações/versão do servidor
- GET  /instance/connectionState/{instance}      -> estado da conexão da instância
- GET  /group/fetchAllGroups/{instance}          -> grupos em que a instância participa
- POST /message/sendText/{instance}              -> mensagem de texto
- POST /message/sendMedia/{instance}             -> imagem ou documento (base64)
"""
import base64
import logging
import mimetypes
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from backend.app.core import config

logger = logging.getLogger("ExcelAutomation")

# Tipos MIME explícitos para os formatos mais comuns (o mimetypes do Windows depende do registro
# e varia entre máquinas). Demais extensões: mimetypes ou application/octet-stream.
KNOWN_MIMETYPES = {
    ".pdf": "application/pdf",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12",
    ".xlsb": "application/vnd.ms-excel.sheet.binary.macroEnabled.12",
    ".xls": "application/vnd.ms-excel",
    ".csv": "text/csv",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".txt": "text/plain",
    ".zip": "application/zip",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}

# Limite de segurança para anexos (a Evolution/WhatsApp rejeitam arquivos muito grandes)
MAX_MEDIA_BYTES = 60 * 1024 * 1024


class EvolutionError(Exception):
    def __init__(self, message: str, status_code: Optional[int] = None, response_text: Optional[str] = None):
        super().__init__(message)
        self.status_code = status_code
        self.response_text = response_text


class EvolutionClient:
    def __init__(
        self,
        base_url: Optional[str] = None,
        instance: Optional[str] = None,
        token: Optional[str] = None,
        timeout: Optional[float] = None,
        transport: Optional[httpx.BaseTransport] = None,
        retries: int = 2,
    ):
        self.base_url = (base_url if base_url is not None else config.EVO_API_URL).rstrip("/")
        self.instance = instance if instance is not None else config.EVO_API_INSTANCE
        self.token = token if token is not None else config.EVO_API_TOKEN
        self.timeout = timeout if timeout is not None else config.EVO_API_TIMEOUT
        self.retries = max(1, retries)
        self._transport = transport

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.instance and self.token)

    # ------------------------------------------------------------------
    # Infraestrutura
    # ------------------------------------------------------------------
    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.base_url,
            headers={"apikey": self.token, "Content-Type": "application/json"},
            timeout=self.timeout,
            transport=self._transport,
        )

    def _request(self, method: str, path: str, **kwargs) -> Any:
        if not self.is_configured:
            raise EvolutionError("Evolution API não configurada (EVO_API_URL, EVO_API_INSTANCE, EVO_API_TOKEN).")

        last_error: Optional[EvolutionError] = None
        for attempt in range(1, self.retries + 1):
            try:
                with self._client() as client:
                    resp = client.request(method, path, **kwargs)
            except httpx.HTTPError as e:
                last_error = EvolutionError(f"Falha de comunicação com a Evolution API: {e}")
            else:
                if resp.status_code < 400:
                    try:
                        return resp.json()
                    except ValueError:
                        return resp.text
                text = resp.text[:500]
                last_error = EvolutionError(
                    f"Evolution API retornou HTTP {resp.status_code}: {text}",
                    status_code=resp.status_code,
                    response_text=text,
                )
                # Erros 4xx são definitivos (payload/numero inválido, token errado)
                if resp.status_code < 500:
                    raise last_error

            if attempt < self.retries:
                time.sleep(2 * attempt)

        assert last_error is not None
        raise last_error

    # ------------------------------------------------------------------
    # Consultas
    # ------------------------------------------------------------------
    def get_info(self) -> Dict[str, Any]:
        data = self._request("GET", "/")
        return data if isinstance(data, dict) else {}

    def connection_state(self) -> Optional[str]:
        data = self._request("GET", f"/instance/connectionState/{self.instance}")
        if isinstance(data, dict):
            inst = data.get("instance") or {}
            return inst.get("state") or data.get("state")
        return None

    def fetch_groups(self) -> List[Dict[str, Any]]:
        data = self._request("GET", f"/group/fetchAllGroups/{self.instance}", params={"getParticipants": "false"})
        if not isinstance(data, list):
            return []
        return [
            {"id": g.get("id"), "subject": g.get("subject") or g.get("id"), "size": g.get("size")}
            for g in data
            if isinstance(g, dict) and g.get("id")
        ]

    # ------------------------------------------------------------------
    # Envio
    # ------------------------------------------------------------------
    def send_text(self, number: str, text: str) -> Any:
        return self._request(
            "POST",
            f"/message/sendText/{self.instance}",
            json={"number": number, "text": text},
        )

    @staticmethod
    def build_media_payload(number: str, file_path: str, mediatype: str, caption: Optional[str] = None) -> Dict[str, Any]:
        path = Path(file_path)
        size = path.stat().st_size
        if size > MAX_MEDIA_BYTES:
            raise EvolutionError(f"Arquivo excede o limite de {MAX_MEDIA_BYTES // (1024 * 1024)} MB: {path.name}")

        mimetype = KNOWN_MIMETYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0]
        if not mimetype:
            mimetype = "application/octet-stream" if mediatype == "document" else "image/png"

        payload: Dict[str, Any] = {
            "number": number,
            "mediatype": mediatype,
            "mimetype": mimetype,
            "media": base64.b64encode(path.read_bytes()).decode("ascii"),
            "fileName": path.name,
        }
        if caption:
            payload["caption"] = caption
        return payload

    def send_media(self, number: str, file_path: str, mediatype: str, caption: Optional[str] = None) -> Any:
        if mediatype not in ("image", "document"):
            raise ValueError(f"mediatype inválido: {mediatype}")
        payload = self.build_media_payload(number, file_path, mediatype, caption)
        return self._request("POST", f"/message/sendMedia/{self.instance}", json=payload)
