from __future__ import annotations

import json
import secrets
import sqlite3
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .auth import (
    hash_password,
    hash_token,
    new_session_token,
    normalize_email,
    valid_email,
    verify_password,
)
from .config import Settings
from .db import Database
from .documents import DocumentError, extract_document, ocr_available
from .external import ExternalToolError, generate_image, tools_catalog, web_search
from .models import (
    ChatRequest,
    ChatResponse,
    CodeRequest,
    ConversationCreate,
    ConversationRename,
    DocumentActionRequest,
    FeedbackRequest,
    ImageRequest,
    LoginRequest,
    MemoryCreate,
    RegisterRequest,
    WebSearchRequest,
)
from .providers import ProviderError, generate_reply, provider_catalog, stream_reply
from .retrieval import TfidfIndex, chunk_text, compare_documents, extractive_summary
from .tools import (
    SandboxError,
    extract_memory_facts,
    maybe_run_tool,
    run_safe_code,
    summarize_conversation,
)

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
SESSION_COOKIE = "safa_session"
GUEST_COOKIE = "safa_guest"


class RateLimiter:
    """Tiny in-process limiter; enough for a self-hosted single instance."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window_seconds: int = 60) -> None:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and hits[0] < now - window_seconds:
            hits.popleft()
        if len(hits) >= limit:
            raise HTTPException(
                status_code=429,
                detail="طلبات كثيرة جدًا. انتظر قليلًا ثم حاول مجددًا.",
            )
        hits.append(now)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    db = Database(settings.db_path)
    limiter = RateLimiter()
    app = FastAPI(
        title="Safa AI",
        description=(
            "Arabic-first AI assistant platform with accounts, local memory, "
            "document search, streaming, and pluggable model providers."
        ),
        version=__version__,
    )
    app.state.settings = settings
    app.state.db = db
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), geolocation=(), microphone=(self)"
        )
        return response

    # -- identity ----------------------------------------------------------
    def current_user(request: Request) -> dict[str, Any] | None:
        token = request.cookies.get(SESSION_COOKIE)
        if not token:
            auth = request.headers.get("authorization", "")
            if auth.lower().startswith("bearer "):
                token = auth[7:].strip()
        if not token:
            return None
        return db.user_for_session(hash_token(token))

    def owner_key(request: Request, response: Response | None = None) -> str:
        user = current_user(request)
        if user:
            return f"user:{user['id']}"
        guest = request.cookies.get(GUEST_COOKIE, "")
        if not guest or len(guest) > 80:
            guest = uuid.uuid4().hex
            if response is not None:
                response.set_cookie(
                    GUEST_COOKIE,
                    guest,
                    max_age=60 * 60 * 24 * 365,
                    httponly=True,
                    samesite="lax",
                    secure=settings.cookie_secure,
                )
            request.state.new_guest = guest
        return f"guest:{guest}"

    def client_key(request: Request) -> str:
        return request.client.host if request.client else "unknown"

    def start_session(response: Response, user: dict[str, Any], request: Request) -> str:
        guest_cookie = request.cookies.get(GUEST_COOKIE)
        if guest_cookie:
            db.claim_guest_data(f"guest:{guest_cookie}", f"user:{user['id']}")
        token = new_session_token()
        db.create_session(hash_token(token), int(user["id"]), settings.session_days)
        response.set_cookie(
            SESSION_COOKIE,
            token,
            max_age=60 * 60 * 24 * settings.session_days,
            httponly=True,
            samesite="lax",
            secure=settings.cookie_secure,
        )
        return token

    # -- health / catalog --------------------------------------------------
    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "safa-ai",
            "version": __version__,
            "ocr_available": ocr_available(settings.tesseract_cmd),
        }

    @app.get("/api/providers")
    def providers() -> list[dict]:
        return provider_catalog(settings)

    @app.get("/api/tools")
    def tools() -> dict[str, Any]:
        catalog = tools_catalog(settings)
        catalog["ocr"] = {
            "configured": ocr_available(settings.tesseract_cmd),
            "note": (
                "Tesseract متاح على الخادم"
                if ocr_available(settings.tesseract_cmd)
                else "Tesseract غير مثبت على الخادم؛ الصور تُحفظ مع حالة ocr_unavailable"
            ),
        }
        return catalog

    # -- auth --------------------------------------------------------------
    @app.post("/api/auth/register", status_code=201)
    def register(payload: RegisterRequest, request: Request, response: Response) -> dict:
        limiter.check(f"auth:{client_key(request)}", limit=10, window_seconds=300)
        email = normalize_email(payload.email)
        if not valid_email(email):
            raise HTTPException(status_code=422, detail="أدخل بريدًا إلكترونيًا صحيحًا.")
        try:
            user = db.create_user(
                email, payload.display_name.strip(), hash_password(payload.password)
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409, detail="يوجد حساب بهذا البريد مسبقًا."
            ) from exc
        token = start_session(response, user, request)
        return {"user": user, "token": token, "guest": False}

    @app.post("/api/auth/login")
    def login(payload: LoginRequest, request: Request, response: Response) -> dict:
        limiter.check(f"auth:{client_key(request)}", limit=20, window_seconds=300)
        email = normalize_email(payload.email)
        record = db.get_user_by_email(email)
        if record is None or not verify_password(payload.password, record["password_hash"]):
            raise HTTPException(
                status_code=401, detail="البريد الإلكتروني أو كلمة السر غير صحيحة."
            )
        user = db.get_user(int(record["id"]))
        assert user is not None
        token = start_session(response, user, request)
        return {"user": user, "token": token, "guest": False}

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response) -> dict[str, bool]:
        token = request.cookies.get(SESSION_COOKIE)
        if token:
            db.delete_session(hash_token(token))
        response.delete_cookie(SESSION_COOKIE)
        return {"ok": True}

    @app.get("/api/auth/me")
    def me(request: Request, response: Response) -> dict[str, Any]:
        user = current_user(request)
        if user:
            return {"user": user, "guest": False}
        owner_key(request, response)
        return {"user": None, "guest": True}

    # -- conversations -----------------------------------------------------
    @app.post("/api/conversations", status_code=201)
    def create_conversation(
        payload: ConversationCreate, request: Request, response: Response
    ) -> dict:
        return db.create_conversation(payload.title, owner_key=owner_key(request, response))

    @app.get("/api/conversations")
    def list_conversations(
        request: Request, response: Response, q: str = Query(default="", max_length=200)
    ) -> list[dict]:
        return db.list_conversations(owner_key=owner_key(request, response), query=q)

    @app.get("/api/conversations/{conversation_id}")
    def get_conversation(
        conversation_id: int, request: Request, response: Response
    ) -> dict:
        conversation = db.get_conversation(
            conversation_id, owner_key=owner_key(request, response)
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return conversation

    @app.patch("/api/conversations/{conversation_id}")
    def rename_conversation(
        conversation_id: int,
        payload: ConversationRename,
        request: Request,
        response: Response,
    ) -> dict:
        conversation = db.rename_conversation(
            conversation_id, payload.title, owner_key=owner_key(request, response)
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return conversation

    @app.delete("/api/conversations/{conversation_id}", status_code=204)
    def delete_conversation(
        conversation_id: int, request: Request, response: Response
    ) -> None:
        if not db.delete_conversation(
            conversation_id, owner_key=owner_key(request, response)
        ):
            raise HTTPException(status_code=404, detail="Conversation not found")

    @app.post("/api/messages/{message_id}/feedback")
    def message_feedback(
        message_id: int, payload: FeedbackRequest, request: Request, response: Response
    ) -> dict:
        message = db.set_message_feedback(
            message_id, payload.feedback, owner_key=owner_key(request, response)
        )
        if message is None:
            raise HTTPException(status_code=404, detail="Message not found")
        return message

    # -- memories ----------------------------------------------------------
    @app.get("/api/memories")
    def list_memories(request: Request, response: Response) -> list[dict]:
        return db.list_memories(owner_key=owner_key(request, response))

    @app.post("/api/memories", status_code=201)
    def create_memory(
        payload: MemoryCreate, request: Request, response: Response
    ) -> dict:
        return db.upsert_memory(
            owner_key(request, response), payload.key, payload.value, source="manual"
        )

    @app.delete("/api/memories/{memory_id}", status_code=204)
    def delete_memory(memory_id: int, request: Request, response: Response) -> None:
        if not db.delete_memory(memory_id, owner_key=owner_key(request, response)):
            raise HTTPException(status_code=404, detail="Memory not found")

    # -- chat --------------------------------------------------------------
    async def prepare_chat(
        payload: ChatRequest, owner: str
    ) -> dict[str, Any]:
        message = payload.message.strip()
        if payload.conversation_id is None:
            conversation = db.create_conversation(message[:60], owner_key=owner)
            conversation_id = int(conversation["id"])
            history: list[dict] = []
            summary = ""
        else:
            conversation = db.get_conversation(payload.conversation_id, owner_key=owner)
            if conversation is None:
                raise HTTPException(status_code=404, detail="Conversation not found")
            conversation_id = payload.conversation_id
            history = conversation["messages"]
            summary = conversation.get("summary", "")

        citations = []
        if payload.use_documents:
            citations = TfidfIndex(
                db.all_chunks(owner, document_ids=payload.document_ids or None)
            ).search(message, limit=5)

        web_sources: list[dict[str, str]] = []
        if payload.use_web:
            try:
                web_sources = await web_search(settings, message, limit=5)
            except ExternalToolError as exc:
                raise HTTPException(status_code=501, detail=str(exc)) from exc

        for key, value in extract_memory_facts(message):
            db.upsert_memory(owner, key, value, source="chat")

        db.add_message(
            conversation_id, "user", message, provider=payload.provider, model=payload.model
        )
        return {
            "message": message,
            "conversation_id": conversation_id,
            "history": history,
            "summary": summary,
            "citations": citations,
            "web_sources": web_sources,
            "memories": db.list_memories(owner),
        }

    def finish_chat(
        context: dict[str, Any],
        reply: str,
        provider: str,
        model: str | None,
        citations: list[dict],
    ) -> dict[str, Any]:
        saved = db.add_message(
            context["conversation_id"], "assistant", reply, provider=provider, model=model
        )
        messages = db.list_messages(context["conversation_id"])
        db.set_conversation_summary(
            context["conversation_id"], summarize_conversation(messages)
        )
        return saved

    @app.post("/api/chat", response_model=ChatResponse)
    async def chat(payload: ChatRequest, request: Request, response: Response) -> ChatResponse:
        owner = owner_key(request, response)
        limiter.check(f"chat:{owner}:{client_key(request)}", limit=60)
        context = await prepare_chat(payload, owner)
        citations = context["citations"]
        tool_reply = maybe_run_tool(context["message"])
        if tool_reply is not None:
            reply, model, citations = tool_reply, "safa-tools", []
        else:
            try:
                reply, model = await generate_reply(
                    settings=settings,
                    provider=payload.provider,
                    model=payload.model,
                    history=context["history"],
                    message=context["message"],
                    citations=citations,
                    memories=context["memories"],
                    web_sources=context["web_sources"],
                    summary=context["summary"],
                )
            except ProviderError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
        saved = finish_chat(context, reply, payload.provider, model, citations)
        return ChatResponse(
            conversation_id=context["conversation_id"],
            reply=reply,
            provider=payload.provider,
            model=model,
            citations=citations,
            web_sources=context["web_sources"],
            message=saved,
        )

    @app.post("/api/chat/stream")
    async def chat_stream(payload: ChatRequest, request: Request) -> StreamingResponse:
        # Cookies cannot be set on a streaming response after iteration starts
        # in every client, so guest identity is resolved before streaming and
        # also returned in the meta event for API clients.
        guest = request.cookies.get(GUEST_COOKIE, "")
        user = current_user(request)
        if user:
            owner = f"user:{user['id']}"
            new_guest = None
        elif guest:
            owner = f"guest:{guest}"
            new_guest = None
        else:
            new_guest = uuid.uuid4().hex
            owner = f"guest:{new_guest}"
        limiter.check(f"chat:{owner}:{client_key(request)}", limit=60)
        context = await prepare_chat(payload, owner)

        async def events():
            def event(name: str, data: dict[str, Any]) -> str:
                return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

            yield event(
                "meta",
                {
                    "conversation_id": context["conversation_id"],
                    "citations": context["citations"],
                    "web_sources": context["web_sources"],
                    "guest_id": new_guest,
                },
            )
            citations = context["citations"]
            tool_reply = maybe_run_tool(context["message"])
            reply_parts: list[str] = []
            model: str | None = payload.model
            try:
                if tool_reply is not None:
                    citations = []
                    model = "safa-tools"
                    reply_parts.append(tool_reply)
                    yield event("token", {"token": tool_reply})
                else:
                    async for token, selected_model in stream_reply(
                        settings=settings,
                        provider=payload.provider,
                        model=payload.model,
                        history=context["history"],
                        message=context["message"],
                        citations=citations,
                        memories=context["memories"],
                        web_sources=context["web_sources"],
                        summary=context["summary"],
                    ):
                        model = selected_model
                        reply_parts.append(token)
                        yield event("token", {"token": token})
            except ProviderError as exc:
                yield event("error", {"detail": str(exc)})
                return
            reply = "".join(reply_parts)
            saved = finish_chat(context, reply, payload.provider, model, citations)
            yield event(
                "done",
                {
                    "conversation_id": context["conversation_id"],
                    "reply": reply,
                    "provider": payload.provider,
                    "model": model,
                    "citations": citations,
                    "web_sources": context["web_sources"],
                    "message": saved,
                },
            )

        response = StreamingResponse(events(), media_type="text/event-stream")
        response.headers["Cache-Control"] = "no-cache"
        response.headers["X-Accel-Buffering"] = "no"
        if new_guest:
            response.set_cookie(
                GUEST_COOKIE,
                new_guest,
                max_age=60 * 60 * 24 * 365,
                httponly=True,
                samesite="lax",
                secure=settings.cookie_secure,
            )
        return response

    # -- documents ---------------------------------------------------------
    @app.post("/api/documents", status_code=201)
    async def upload_document(
        request: Request, response: Response, file: UploadFile = File(...)
    ) -> dict:
        owner = owner_key(request, response)
        limiter.check(f"upload:{owner}:{client_key(request)}", limit=30)
        data = await file.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise HTTPException(status_code=413, detail="File is too large")
        filename = Path(file.filename or "document.txt").name
        try:
            extracted = extract_document(
                filename,
                data,
                tesseract_cmd=settings.tesseract_cmd,
                ocr_languages=settings.ocr_languages,
            )
        except DocumentError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        chunks = chunk_text(extracted.text)
        if not chunks:
            raise HTTPException(
                status_code=422, detail="No readable text was found in this file."
            )
        return db.add_document(
            filename,
            file.content_type,
            chunks,
            owner_key=owner,
            kind=extracted.kind,
            status=extracted.status,
            metadata=extracted.metadata,
        )

    @app.get("/api/documents")
    def list_documents(request: Request, response: Response) -> list[dict]:
        return db.list_documents(owner_key=owner_key(request, response))

    @app.delete("/api/documents/{document_id}", status_code=204)
    def delete_document(document_id: int, request: Request, response: Response) -> None:
        if not db.delete_document(document_id, owner_key=owner_key(request, response)):
            raise HTTPException(status_code=404, detail="Document not found")

    @app.get("/api/search")
    def search(
        request: Request,
        response: Response,
        q: str = Query(min_length=1),
        limit: int = Query(default=4, ge=1, le=20),
    ) -> list[dict]:
        owner = owner_key(request, response)
        return TfidfIndex(db.all_chunks(owner)).search(q, limit=limit)

    @app.post("/api/documents/summarize")
    def summarize_documents(
        payload: DocumentActionRequest, request: Request, response: Response
    ) -> dict[str, Any]:
        owner = owner_key(request, response)
        results = []
        for document_id in payload.document_ids:
            found = db.document_text(document_id, owner_key=owner)
            if found is None:
                raise HTTPException(status_code=404, detail="Document not found")
            document, text = found
            results.append(
                {
                    "document_id": document_id,
                    "filename": document["filename"],
                    "summary": extractive_summary(text, max_sentences=6),
                }
            )
        return {"results": results, "method": "extractive-local"}

    @app.post("/api/documents/compare")
    def compare_selected_documents(
        payload: DocumentActionRequest, request: Request, response: Response
    ) -> dict[str, Any]:
        if len(payload.document_ids) < 2:
            raise HTTPException(
                status_code=422, detail="اختر مستندين على الأقل للمقارنة."
            )
        owner = owner_key(request, response)
        documents = []
        for document_id in payload.document_ids:
            found = db.document_text(document_id, owner_key=owner)
            if found is None:
                raise HTTPException(status_code=404, detail="Document not found")
            document, text = found
            documents.append((document["filename"], text))
        return {"comparison": compare_documents(documents), "method": "extractive-local"}

    # -- tools -------------------------------------------------------------
    @app.post("/api/tools/web-search")
    async def tool_web_search(
        payload: WebSearchRequest, request: Request, response: Response
    ) -> dict[str, Any]:
        owner = owner_key(request, response)
        limiter.check(f"web:{owner}:{client_key(request)}", limit=30)
        try:
            results = await web_search(settings, payload.query, limit=payload.limit)
        except ExternalToolError as exc:
            raise HTTPException(status_code=501, detail=str(exc)) from exc
        return {"query": payload.query, "results": results}

    @app.post("/api/tools/image")
    async def tool_image(
        payload: ImageRequest, request: Request, response: Response
    ) -> dict[str, Any]:
        owner = owner_key(request, response)
        limiter.check(f"image:{owner}:{client_key(request)}", limit=20)
        try:
            return await generate_image(settings, payload.prompt, size=payload.size)
        except ExternalToolError as exc:
            raise HTTPException(status_code=501, detail=str(exc)) from exc

    @app.post("/api/tools/code")
    def tool_code(
        payload: CodeRequest, request: Request, response: Response
    ) -> dict[str, Any]:
        owner = owner_key(request, response)
        limiter.check(f"code:{owner}:{client_key(request)}", limit=60)
        try:
            return run_safe_code(payload.code)
        except SandboxError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


app = create_app()
