from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=200)
    display_name: str = Field(default="", max_length=80)


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=200)


class ConversationCreate(BaseModel):
    title: str = Field(default="محادثة جديدة", max_length=120)


class ConversationRename(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12000)
    conversation_id: int | None = None
    provider: str = Field(default="demo", max_length=80)
    model: str | None = Field(default=None, max_length=160)
    use_documents: bool = True
    use_web: bool = False
    document_ids: list[int] = Field(default_factory=list, max_length=20)


class Citation(BaseModel):
    document_id: int
    filename: str
    chunk_id: int
    position: int
    score: float
    excerpt: str


class WebSource(BaseModel):
    title: str
    url: str
    snippet: str = ""


class ChatResponse(BaseModel):
    conversation_id: int
    reply: str
    provider: str
    model: str | None = None
    citations: list[Citation] = []
    web_sources: list[WebSource] = []
    message: dict[str, Any]


class FeedbackRequest(BaseModel):
    feedback: int = Field(ge=-1, le=1)


class MemoryCreate(BaseModel):
    key: str = Field(min_length=1, max_length=80)
    value: str = Field(min_length=1, max_length=1000)


class DocumentActionRequest(BaseModel):
    document_ids: list[int] = Field(min_length=1, max_length=10)
    question: str = Field(default="", max_length=2000)


class WebSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=5, ge=1, le=10)


class ImageRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)
    size: str = Field(default="1024x1024", max_length=20)


class CodeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=8000)
