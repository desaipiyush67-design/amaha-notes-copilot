"""FastAPI app: JSON API + a single-page UI."""
from __future__ import annotations

import hmac
import logging
import secrets
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import pipeline
from .config import Settings, get_provider
from .llm import LLMError

ROOT = Path(__file__).resolve().parent
SAMPLES = ROOT.parent / "data" / "transcripts"
log = logging.getLogger("notes-copilot")   # logs ids and timings only, never transcript text


class NoteRequest(BaseModel):
    transcript: str = Field(..., max_length=100_000)
    known_names: list[str] = Field(default_factory=list, max_length=20,
                                   description="Names to redact that the rules might miss.")


class NoteStore:
    """In-memory, TTL-bound. Holds redacted notes + the PII map. Nothing touches disk."""

    def __init__(self, ttl: int, max_items: int = 200) -> None:
        self.ttl, self.max_items = ttl, max_items
        self._d: dict[str, tuple[float, pipeline.NoteResult]] = {}
        self._lock = threading.Lock()

    def put(self, res: pipeline.NoteResult) -> str:
        nid = secrets.token_urlsafe(16)
        with self._lock:
            self._purge()
            if len(self._d) >= self.max_items:
                self._d.pop(next(iter(self._d)))
            self._d[nid] = (time.time() + self.ttl, res)
        return nid

    def get(self, nid: str) -> pipeline.NoteResult | None:
        with self._lock:
            self._purge()
            item = self._d.get(nid)
            return item[1] if item else None

    def delete(self, nid: str) -> bool:
        with self._lock:
            return self._d.pop(nid, None) is not None

    def _purge(self) -> None:
        now = time.time()
        for k in [k for k, (exp, _) in self._d.items() if exp < now]:
            del self._d[k]


def create_app(settings: Settings | None = None, provider=None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="Notes Copilot", version="1.0.0", docs_url="/docs", redoc_url=None)
    store = NoteStore(settings.note_ttl_seconds)
    hits: dict[str, deque] = defaultdict(deque)
    state = {"provider": provider}

    def get_prov():
        if state["provider"] is None:
            try:
                state["provider"] = get_provider(settings)
            except (LLMError, ValueError) as e:
                raise HTTPException(503, f"LLM provider not configured: {e}")
        return state["provider"]

    def guard(request: Request, x_access_token: str = Header(default="")) -> None:
        if settings.access_token and not hmac.compare_digest(x_access_token, settings.access_token):
            raise HTTPException(401, "Missing or wrong access token.")
        ip = request.client.host if request.client else "?"
        q, now = hits[ip], time.time()
        while q and q[0] < now - 60:
            q.popleft()
        if len(q) >= settings.rate_limit_per_min:
            raise HTTPException(429, "Too many requests. Try again in a minute.")
        q.append(now)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api"):
            resp.headers["Cache-Control"] = "no-store"
        if not request.url.path.startswith("/docs"):
            resp.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                "connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
        return resp

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(ROOT / "static" / "index.html")

    @app.get("/healthz")
    def health():
        return {"ok": True, "provider": settings.llm_provider,
                "auth": bool(settings.access_token)}

    @app.get("/api/samples")
    def samples():
        return sorted(p.stem for p in SAMPLES.glob("*.txt"))

    @app.get("/api/samples/{name}")
    def sample(name: str):
        path = SAMPLES / f"{name}.txt"
        if not name.replace("_", "").isalnum() or not path.is_file():
            raise HTTPException(404, "No such sample.")
        return {"name": name, "transcript": path.read_text(encoding="utf-8")}

    @app.post("/api/notes", dependencies=[Depends(guard)])
    def create_note(req: NoteRequest):
        prov = get_prov()
        t0 = time.time()
        try:
            res = pipeline.run(req.transcript, prov, req.known_names, settings.max_chars)
        except pipeline.InputError as e:
            raise HTTPException(422, str(e))
        except LLMError as e:
            raise HTTPException(502, f"LLM call failed: {e}")
        nid = store.put(res)
        log.info("note %s created in %.2fs lines=%d", nid[:6], time.time() - t0, len(res.lines))
        return {"note_id": nid, "expires_in_seconds": settings.note_ttl_seconds, **res.public()}

    @app.post("/api/notes/{nid}/reidentify", dependencies=[Depends(guard)])
    def reidentify(nid: str):
        res = store.get(nid)
        if not res:
            raise HTTPException(404, "Note not found or expired.")
        log.info("note %s re-identified", nid[:6])      # audit trail
        return {"note_markdown": res.redactor.reidentify(res.note_markdown)}

    @app.delete("/api/notes/{nid}", dependencies=[Depends(guard)])
    def delete_note(nid: str):
        if not store.delete(nid):
            raise HTTPException(404, "Note not found or expired.")
        return {"deleted": True}

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error on %s", request.url.path)
        return JSONResponse({"detail": "Internal error."}, status_code=500)

    return app


app = create_app()
