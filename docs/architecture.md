# Architecture

Safa AI is intentionally small, readable, and dependency-light.

```text
Arabic RTL web UI
        │
        ▼
FastAPI application ─────► Provider layer ─────► Demo / OpenAI-compatible / Ollama
        │
        ├──► SQLite: conversations, messages, documents, chunks
        ├──► TF-IDF retrieval: ranked excerpts with citations
        └──► Safe tools: arithmetic calculator and UTC time
```

## Modules

- `app/main.py` — HTTP routes and application factory.
- `app/db.py` — SQLite persistence.
- `app/providers.py` — provider catalog and chat generation.
- `app/retrieval.py` — Arabic/English tokenization, chunking, and TF-IDF search.
- `app/documents.py` — TXT, Markdown, and PDF text extraction.
- `app/tools.py` — allow-listed local tools; no shell execution.
- `static/` — responsive Arabic RTL interface with no build step.

## Request flow

1. The user sends a message and selects a provider.
2. The backend optionally searches uploaded document chunks with TF-IDF.
3. Matching excerpts are passed as context to the selected provider and returned as citations.
4. The user and assistant messages are stored in SQLite.
5. Simple calculator/time requests are handled locally before provider generation.
