"""HTTP API and app start-up."""

import unicodedata
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import library
from .answer import answer
from .auth import COOKIE, Auth, require_app_request
from .config import Settings
from .db import Database
from .extract import UnreadableFile, detect_kind, extract_in_sandbox
from .security import BodySizeLimitMiddleware, RateLimiter, SecurityHeadersMiddleware

FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "dist"
FORM_OVERHEAD = 10_000  # multipart boundaries and field names


class Login(BaseModel):
    password: str = Field(max_length=200)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1_000)
    document_ids: list[int] | None = Field(default=None, max_length=1_000)


def clean_name(name: str | None) -> str:
    """The name is only shown, never used as a path. This keeps it short and printable."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    text = "".join(c for c in base if unicodedata.category(c)[0] != "C").strip()
    stem, dot, ending = text.rpartition(".")
    return f"{stem[:150]}{dot}{ending[:10]}" or "Untitled"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    db = Database(settings.database_path)
    auth = Auth(settings, db)
    login_limit, upload_limit, question_limit = RateLimiter(5), RateLimiter(20), RateLimiter(30)

    app = FastAPI(title="AI Document Assistant", version="1.0.0", docs_url=None, redoc_url=None)
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_upload_bytes + FORM_OVERHEAD)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.host_list)
    app.add_middleware(SecurityHeadersMiddleware)

    public = APIRouter(prefix="/api", dependencies=[Depends(require_app_request)])
    private = APIRouter(
        prefix="/api", dependencies=[Depends(require_app_request), Depends(auth.require)]
    )

    @public.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @public.post("/login", status_code=204, dependencies=[Depends(login_limit)])
    def login(body: Login, response: Response) -> None:
        if not auth.password_matches(body.password):
            raise HTTPException(401, "The password is not correct.")
        response.set_cookie(
            COOKIE,
            auth.create_session(),
            max_age=settings.session_hours * 3600,
            httponly=True,
            samesite="strict",
            secure=settings.cookie_secure,
        )

    @private.post("/logout", status_code=204)
    def logout(request: Request, response: Response) -> None:
        auth.end_session(request.cookies.get(COOKIE, ""))
        response.delete_cookie(COOKIE)

    @private.get("/documents")
    def documents() -> dict:
        return {
            "documents": library.list_documents(db),
            "model": settings.ollama_model or None,
            "max_upload_mb": settings.max_upload_mb,
        }

    @private.post("/documents", status_code=201, dependencies=[Depends(upload_limit)])
    def upload(file: UploadFile) -> dict:
        data = file.file.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise HTTPException(413, f"The file is larger than {settings.max_upload_mb} MB.")
        name = clean_name(file.filename)
        try:
            kind = detect_kind(name, data)
            sections = extract_in_sandbox(kind, data, settings.extract_timeout_seconds)
            return library.add_document(db, name, data, sections, settings.max_documents)
        except UnreadableFile as problem:
            raise HTTPException(422, str(problem)) from None
        except (library.AlreadyAdded, library.LibraryFull) as problem:
            raise HTTPException(409, str(problem)) from None

    @private.delete("/documents/{document_id}", status_code=204)
    def remove(document_id: int) -> None:
        if not library.delete_document(db, document_id):
            raise HTTPException(404, "This document no longer exists.")

    @private.post("/ask", dependencies=[Depends(question_limit)])
    def ask(body: Question) -> dict:
        return answer(db, body.question, body.document_ids, settings)

    app.include_router(public)
    app.include_router(private)
    if FRONTEND.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
    return app
