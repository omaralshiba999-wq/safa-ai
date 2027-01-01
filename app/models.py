from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ConversationCreate(BaseModel):
    title: str = "محادثة جديدة"


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12000)
    conversation_id: int | None = None
    provider: Literal["demo", "openai-compatible", "ollama"] = "demo"
    model: str | None = None
    use_documents: bool = True


class Citation(BaseModel):
    document_id: int
    filename: str
    chunk_id: int
    position: int
    score: float
    excerpt: str


class ChatResponse(BaseModel):
    conversation_id: int
    reply: str
    provider: str
    citations: list[Citation] = []
    message: dict[str, Any]
