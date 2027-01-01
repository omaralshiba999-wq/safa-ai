from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import Settings
from .db import Database
from .documents import DocumentError, extract_text
from .models import ChatRequest, ChatResponse, ConversationCreate
from .providers import ProviderError, generate_reply, provider_catalog
from .retrieval import TfidfIndex, chunk_text
from .tools import maybe_run_tool

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    db = Database(settings.db_path)
    app = FastAPI(
        title="Safa AI",
        description="Arabic-first AI assistant platform with local memory and document search.",
        version=__version__,
    )
    app.state.settings = settings
    app.state.db = db

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "safa-ai", "version": __version__}

    @app.get("/api/providers")
    def providers() -> list[dict]:
        return provider_catalog(settings)

    @app.post("/api/conversations", status_code=201)
    def create_conversation(payload: ConversationCreate) -> dict:
        return db.create_conversation(payload.title)

    @app.get("/api/conversations")
    def list_conversations() -> list[dict]:
        return db.list_conversations()

    @app.get("/api/conversations/{conversation_id}")
    def get_conversation(conversation_id: int) -> dict:
        conversation = db.get_conversation(conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return conversation

    @app.delete("/api/conversations/{conversation_id}", status_code=204)
    def delete_conversation(conversation_id: int) -> None:
        if not db.delete_conversation(conversation_id):
            raise HTTPException(status_code=404, detail="Conversation not found")

    @app.post("/api/chat", response_model=ChatResponse)
    async def chat(payload: ChatRequest) -> ChatResponse:
        message = payload.message.strip()
        if payload.conversation_id is None:
            title = message[:60] or "محادثة جديدة"
            conversation = db.create_conversation(title)
            conversation_id = int(conversation["id"])
            history: list[dict] = []
        else:
            conversation = db.get_conversation(payload.conversation_id)
            if conversation is None:
                raise HTTPException(status_code=404, detail="Conversation not found")
            conversation_id = payload.conversation_id
            history = conversation["messages"]

        citations = []
        if payload.use_documents:
            citations = TfidfIndex(db.all_chunks()).search(message, limit=4)

        db.add_message(conversation_id, "user", message, provider=payload.provider)
        tool_reply = maybe_run_tool(message)
        if tool_reply is not None:
            reply = tool_reply
            citations = []
        else:
            try:
                reply = await generate_reply(
                    settings=settings,
                    provider=payload.provider,
                    model=payload.model,
                    history=history,
                    message=message,
                    citations=citations,
                )
            except ProviderError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc

        saved = db.add_message(conversation_id, "assistant", reply, provider=payload.provider)
        return ChatResponse(
            conversation_id=conversation_id,
            reply=reply,
            provider=payload.provider,
            citations=citations,
            message=saved,
        )

    @app.post("/api/documents", status_code=201)
    async def upload_document(file: UploadFile = File(...)) -> dict:
        data = await file.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise HTTPException(status_code=413, detail="File is too large")
        filename = Path(file.filename or "document.txt").name
        try:
            text = extract_text(filename, data)
        except DocumentError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        chunks = chunk_text(text)
        if not chunks:
            raise HTTPException(status_code=422, detail="No readable text was found in this file.")
        return db.add_document(filename, file.content_type, chunks)

    @app.get("/api/documents")
    def list_documents() -> list[dict]:
        return db.list_documents()

    @app.delete("/api/documents/{document_id}", status_code=204)
    def delete_document(document_id: int) -> None:
        if not db.delete_document(document_id):
            raise HTTPException(status_code=404, detail="Document not found")

    @app.get("/api/search")
    def search(q: str = Query(min_length=1), limit: int = Query(default=4, ge=1, le=20)) -> list[dict]:
        return TfidfIndex(db.all_chunks()).search(q, limit=limit)

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


app = create_app()
