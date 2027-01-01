# Architecture

Safa AI v2 stays intentionally readable: one FastAPI application, one SQLite
database, no frontend build step, and provider/tool integrations behind small
modules with explicit "not configured" states.

```text
Arabic RTL web UI (static/)
        │  cookies (session / guest) + SSE streaming
        ▼
FastAPI application (app/main.py)
        ├── Auth (app/auth.py): PBKDF2 passwords, hashed session tokens
        ├── Provider layer (app/providers.py)
        │     Demo · OpenAI-compatible profiles · Ollama   (streaming)
        ├── SQLite (app/db.py)
        │     users, sessions, conversations, messages,
        │     memories, documents, chunks — all owner-scoped
        ├── Retrieval (app/retrieval.py)
        │     Arabic normalization, hybrid TF-IDF + keyword/phrase,
        │     extractive summary and comparison
        ├── Documents (app/documents.py)
        │     TXT/MD/CSV/PDF/DOCX/XLSX/images (+ local Tesseract OCR)
        └── Tools (app/tools.py, app/external.py)
              calculator, safe AST code sandbox,
              optional web search / image generation

site/  ── browser-only static demo (Cloudflare Worker / GitHub Pages)
```

## Identity and isolation

Every conversation, document, and memory belongs to an `owner_key`:
`user:<id>` for a signed-in account or `guest:<uuid>` for a guest workspace
identified by an HttpOnly cookie. All queries filter by owner, so one user
cannot read another user's data by guessing ids. On register/login, guest
data is claimed into the account. API clients may use
`Authorization: Bearer <session-token>` instead of the cookie.

## Chat flow

1. Resolve identity (session or guest) and apply rate limits.
2. Optionally retrieve document citations (hybrid search) and web results.
3. Extract explicit memory facts from the message ("اسمي…", "تذكّر أن…").
4. Store the user message, then either run a safe local tool or call the
   selected provider/model with system prompt + summary + memories +
   citations + recent history.
5. Stream tokens as Server-Sent Events (`meta`, `token`, `done`, `error`),
   store the assistant message, and refresh the conversation summary.

## Demo provider honesty

Demo is deterministic and offline: document excerpt retrieval, extractive
summaries, memory recall, calculator/time, and a few educational answers.
It is not a language model and says so in its replies. Real generation
requires an OpenAI-compatible endpoint or Ollama configured by the operator.

## Data model

SQLite tables: `users`, `sessions` (token hashes only), `conversations`
(owner, summary), `messages` (provider, model, feedback), `memories`
(unique per owner+key), `documents` (owner, kind, status, metadata),
`chunks`. v1 databases are migrated in place; pre-v2 rows belong to
`guest:legacy`.
