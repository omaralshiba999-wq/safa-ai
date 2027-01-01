# Safa AI

**An Arabic-first AI assistant platform with local memory, document search, and pluggable model providers.**

Safa AI is a working MVP built by **Omar Alshiba**. It combines a responsive Arabic RTL chat interface, a clean FastAPI backend, SQLite conversation memory, document ingestion with cited excerpts, safe local tools, automated tests, Docker support, and CI.

![Safa AI architecture](assets/architecture.svg)

## العربية باختصار

**Safa AI** منصة مساعد ذكاء اصطناعي عربية أولًا: واجهة محادثة عربية، حفظ محلي للمحادثات، رفع مستندات TXT وMarkdown وPDF، بحث داخلها مع عرض المصادر، ووضع Demo يعمل دون أي مفتاح API. يمكن أيضًا ربط أي مزود متوافق مع OpenAI API أو تشغيل نموذج محلي عبر Ollama.

## Features

- **Arabic-first RTL interface** — responsive chat UI with conversation history, provider selection, document upload, and visible sources.
- **Works without an API key** — built-in demo mode for local evaluation, document retrieval, and safe tools.
- **Pluggable providers**
  - Demo provider (offline, deterministic)
  - Any OpenAI-compatible `/chat/completions` endpoint
  - Local Ollama models
- **Local memory** — conversations and messages persist in SQLite.
- **Document Q&A** — upload `.txt`, `.md`, `.markdown`, or `.pdf`; text is chunked and searched with a dependency-free TF-IDF index.
- **Citations** — retrieved excerpts are returned with filename, chunk position, and relevance score.
- **Safe tools** — arithmetic calculator with an AST allow-list (no `eval`) and UTC time.
- **Production basics** — Dockerfile, Docker Compose, health check, GitHub Actions CI, environment-based configuration, and automated tests.

## Architecture

```text
Arabic RTL UI ─► FastAPI ─► Demo / OpenAI-compatible / Ollama
                    │
                    ├──► SQLite memory
                    ├──► TF-IDF document retrieval + citations
                    └──► Safe local tools
```

More detail: [docs/architecture.md](docs/architecture.md) · [docs/security.md](docs/security.md)

## Quick start

Requirements: Python 3.11+

```bash
git clone <your-repository-url>
cd safa-ai
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000>. Demo mode works immediately—no API key required.

Try:

- `احسب 12 * (3 + 4)`
- `كم الساعة الآن؟`
- Upload a Markdown or PDF file, then ask a question about it.

## Configure a real model

Copy `.env.example` values into your shell environment or deployment secrets.

### OpenAI-compatible provider

```bash
export OPENAI_COMPATIBLE_BASE_URL="https://api.openai.com/v1"
export OPENAI_COMPATIBLE_API_KEY="your-key"
export OPENAI_COMPATIBLE_MODEL="gpt-4o-mini"
uvicorn app.main:app --reload
```

The same settings work with other providers that expose an OpenAI-compatible chat completions API.

### Ollama

```bash
ollama pull llama3.1
export OLLAMA_BASE_URL="http://localhost:11434"
export OLLAMA_MODEL="llama3.1"
uvicorn app.main:app --reload
```

Then select **Ollama** in the UI.

## Docker

```bash
docker compose up --build
```

Open <http://127.0.0.1:8000>. SQLite data is stored in the `safa-data` volume.

## API

Interactive OpenAPI docs are available at `/docs` while the server is running.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Service health |
| `GET` | `/api/providers` | Provider catalog and configuration state |
| `POST` | `/api/chat` | Send a message and receive a reply with citations |
| `GET` | `/api/conversations` | List conversations |
| `GET` | `/api/conversations/{id}` | Read a conversation and its messages |
| `DELETE` | `/api/conversations/{id}` | Delete a conversation |
| `POST` | `/api/documents` | Upload and index a document |
| `GET` | `/api/documents` | List indexed documents |
| `DELETE` | `/api/documents/{id}` | Delete a document and its chunks |
| `GET` | `/api/search?q=...` | Search document chunks |

Example:

```bash
curl -X POST http://127.0.0.1:8000/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"message":"احسب 12 * (3 + 4)","provider":"demo"}'
```

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

The test suite covers the API, demo chat persistence, document upload/search/citations, TF-IDF ranking, Arabic tokenization, and calculator safety.

## Project structure

```text
safa-ai/
├── app/
│   ├── main.py          # FastAPI routes and app factory
│   ├── providers.py     # Demo, OpenAI-compatible, Ollama
│   ├── retrieval.py     # Chunking and TF-IDF search
│   ├── documents.py     # TXT/Markdown/PDF extraction
│   ├── db.py            # SQLite persistence
│   └── tools.py         # Safe calculator and time tools
├── static/              # Arabic RTL web interface
├── tests/               # Pytest suite
├── docs/                # Architecture and security notes
├── assets/              # Architecture diagram
├── Dockerfile
├── docker-compose.yml
└── .github/workflows/   # CI
```

## Roadmap

- Streaming responses
- User accounts and per-user workspaces
- Embeddings-based retrieval alongside TF-IDF
- More document formats and OCR
- Conversation export/import
- Evaluation set for Arabic document QA
- Optional voice input/output

## Security

Safa AI is currently an MVP for local or trusted-network use. Read [docs/security.md](docs/security.md) before deploying it publicly. Never commit `.env` files or API keys.

## License

MIT © Omar Alshiba. See [LICENSE](LICENSE).
