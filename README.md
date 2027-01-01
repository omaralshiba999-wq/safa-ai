# Safa AI

**An Arabic-first AI assistant workspace with accounts, personal memory, document Q&A, streaming replies, and pluggable model providers.**

Built by **Omar Alshiba**. Safa AI v2 is a working full-stack application: a responsive Arabic RTL interface, a clean FastAPI backend, SQLite persistence with per-user isolation, hybrid document retrieval with citations, safe local tools, automated tests, Docker support, and CI.

![Safa AI architecture](assets/architecture.svg)

**Live static demo:** <https://safa-ai-demo.omar-phone-finder.workers.dev>
(browser-only demo; the full backend runs via Docker/Python below)

## العربية باختصار

**Safa AI** منصة مساعد ذكاء اصطناعي عربية أولًا: حسابات وتسجيل دخول، وضع ضيف، ذاكرة شخصية، محادثات متدفقة، رفع مستندات PDF وDOCX وXLSX وCSV وصور، بحث وتلخيص ومقارنة مع عرض المصادر، وأدوات آمنة. وضع Demo يعمل دون أي مفتاح API، ويمكن ربط أي مزود متوافق مع OpenAI API أو نموذج محلي عبر Ollama.

> **حدّ صريح:** وضع Demo ليس نموذجًا لغويًا. هو محرك محلي حتمي للبحث في المستندات والذاكرة والأدوات. المحادثة الذكية الكاملة تحتاج مزودًا حقيقيًا تربطه أنت بمفتاحك أو Ollama محليًا.

## Features

- **Accounts & guest mode** — register/login with PBKDF2-hashed passwords, hashed session tokens, HttpOnly cookies (or Bearer tokens for API clients), and strict per-owner isolation of conversations, documents, and memories. Guest work is claimed into the account on register/login.
- **Streaming chat** — Server-Sent Events token streaming for Demo, OpenAI-compatible, and Ollama providers.
- **Multiple providers & models** — pick provider and model in the UI; configure several models and extra named OpenAI-compatible profiles through environment variables.
- **Personal memory** — explicit facts you add in the UI, plus reviewable facts extracted from chat ("اسمي…", "أسكن في…", "تذكّر أن…"), and a rolling conversation summary.
- **Documents** — TXT, Markdown, CSV, PDF, DOCX, XLSX, and images. Image OCR uses a local Tesseract binary (Arabic + English) when installed; otherwise the document is stored with an explicit `ocr_unavailable` status instead of pretending.
- **Retrieval with citations** — Arabic-normalized hybrid TF-IDF + keyword/phrase search, extractive summarization, and document comparison.
- **Tools**
  - Safe calculator and UTC time in chat.
  - Bounded Python-subset sandbox (AST interpreter; no imports, files, network, or `eval`).
  - Optional web search (Brave or Tavily) and image generation (OpenAI-compatible images endpoint) — both clearly report "not configured" until you set keys.
  - Voice input/output through the browser Web Speech API when supported.
- **Polished Arabic RTL UI** — dark/light themes, conversation search/rename/delete, copy/speak/feedback on replies, loading and error states, responsive mobile sidebar.
- **Static public demo** — `site/` is a browser-only demo (no server, no data leaves the browser), deployable to Cloudflare Workers or GitHub Pages.
- **Production basics** — Docker image with Tesseract, Docker Compose, health check, rate limiting, security headers, GitHub Actions CI, environment-based configuration, and an expanded test suite.

## Architecture

```text
Arabic RTL UI ─► FastAPI ─► Demo / OpenAI-compatible profiles / Ollama (streaming)
                    │
                    ├──► Auth: users, hashed sessions, guest workspaces
                    ├──► SQLite: conversations, messages, memories, documents, chunks
                    ├──► Hybrid retrieval + citations, summarize, compare
                    └──► Tools: calculator, safe code sandbox,
                         optional web search / image generation
```

More detail: [docs/architecture.md](docs/architecture.md) ·
[docs/security.md](docs/security.md) ·
[docs/deployment.md](docs/deployment.md) ·
[CHANGELOG.md](CHANGELOG.md)

## Quick start

Requirements: Python 3.11+

```bash
git clone https://github.com/omaralshiba999-wq/safa-ai.git
cd safa-ai
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000>. Demo mode and guest mode work immediately—no API key required.

Try:

- `اسمي عمر وأسكن في لينتس` then `ما اسمي؟`
- `احسب 12 * (3 + 4)`
- Upload a PDF/DOCX/XLSX file, select it, then summarize or compare it.

For image OCR outside Docker, install Tesseract with Arabic and English data
(for example `tesseract-ocr tesseract-ocr-ara tesseract-ocr-eng` on Debian/Ubuntu).

## Configure real models

Copy `.env.example` values into your shell environment or deployment secrets.
Never commit real keys.

### OpenAI-compatible provider (multiple models)

```bash
export OPENAI_COMPATIBLE_BASE_URL="https://api.openai.com/v1"
export OPENAI_COMPATIBLE_API_KEY="your-key"
export OPENAI_COMPATIBLE_MODEL="gpt-4o-mini"
export OPENAI_COMPATIBLE_MODELS="gpt-4o-mini,gpt-4o"
uvicorn app.main:app --reload
```

Extra named providers can be added with `SAFA_PROVIDER_PROFILES_JSON`, where
each profile references its key by environment-variable name (`api_key_env`),
so secrets never live inside the JSON. See `.env.example`.

### Ollama

```bash
ollama pull llama3.1
export OLLAMA_BASE_URL="http://localhost:11434"
export OLLAMA_MODELS="llama3.1,qwen2.5"
uvicorn app.main:app --reload
```

### Optional web search and images

```bash
export SAFA_WEB_SEARCH_PROVIDER="brave"   # or tavily
export SAFA_WEB_SEARCH_API_KEY="your-key"

export SAFA_IMAGE_BASE_URL="https://api.openai.com/v1"
export SAFA_IMAGE_API_KEY="your-key"
export SAFA_IMAGE_MODEL="gpt-image-1"
```

Without these, the UI and API say so explicitly instead of failing silently.

## Docker

```bash
docker compose up --build
```

Open <http://127.0.0.1:8000>. SQLite data is stored in the `safa-data` volume.
The image includes Tesseract (Arabic + English) for OCR.

## Deployment

- **Static demo:** `site/` on Cloudflare Workers (`deploy/cloudflare/`) or
  GitHub Pages (`.github/workflows/pages.yml`). Browser-only; no accounts,
  no server data, no real model.
- **Full backend:** Docker anywhere, or the included `render.yaml` blueprint.
  Set `SAFA_COOKIE_SECURE=true` behind HTTPS and provide provider keys as
  deployment secrets. See [docs/deployment.md](docs/deployment.md) for limits,
  including ephemeral-disk warnings on free tiers.

## API

Interactive OpenAPI docs are available at `/docs` while the server is running.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Service health and OCR availability |
| `GET` | `/api/providers` | Provider/model catalog and configuration state |
| `GET` | `/api/tools` | Tool configuration state |
| `POST` | `/api/auth/register` · `/login` · `/logout` | Local accounts |
| `GET` | `/api/auth/me` | Current user or guest state |
| `POST` | `/api/chat` | Send a message, receive a reply with citations |
| `POST` | `/api/chat/stream` | Same, as Server-Sent Events (`meta`, `token`, `done`, `error`) |
| `GET/POST` | `/api/conversations` | List/search (`?q=`) and create conversations |
| `GET/PATCH/DELETE` | `/api/conversations/{id}` | Read, rename, delete |
| `POST` | `/api/messages/{id}/feedback` | 👍/👎 feedback (`1` / `-1` / `0`) |
| `GET/POST/DELETE` | `/api/memories` | Personal memory facts |
| `POST/GET/DELETE` | `/api/documents` | Upload, list, delete documents |
| `POST` | `/api/documents/summarize` · `/compare` | Extractive summary / comparison |
| `GET` | `/api/search?q=...` | Search your document chunks |
| `POST` | `/api/tools/web-search` · `/image` · `/code` | Optional tools and safe sandbox |

All conversation/document/memory endpoints are scoped to the signed-in user
or the guest workspace cookie.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
node --check static/app.js
```

The suite covers auth and data isolation, guest claiming, streaming,
feedback, provider catalog, DOCX/XLSX/CSV/image uploads, summarize/compare,
the safe code sandbox (including escape attempts), honest unconfigured-tool
errors, retrieval, and calculator safety.

## Project structure

```text
safa-ai/
├── app/
│   ├── main.py          # FastAPI routes, auth, streaming, tools
│   ├── auth.py          # PBKDF2 passwords, session tokens
│   ├── providers.py     # Demo, OpenAI-compatible profiles, Ollama
│   ├── retrieval.py     # Arabic normalization, hybrid search, summaries
│   ├── documents.py     # TXT/MD/CSV/PDF/DOCX/XLSX/image OCR extraction
│   ├── external.py      # Optional web search and image generation
│   ├── db.py            # SQLite persistence with owner isolation
│   └── tools.py         # Calculator, memory extraction, safe code sandbox
├── static/              # Arabic RTL web interface (no build step)
├── site/                # Browser-only static public demo
├── deploy/cloudflare/   # Worker config for the static demo
├── tests/               # Pytest suite
├── docs/                # Architecture, security, deployment
├── Dockerfile
├── docker-compose.yml
├── render.yaml
└── .github/workflows/   # CI and GitHub Pages demo
```

## Roadmap

- Embeddings-based retrieval alongside hybrid TF-IDF
- Password reset and email verification
- Conversation export/import
- Evaluation set for Arabic document QA
- Multi-instance deployment with Postgres and shared rate limiting

## Security

Read [docs/security.md](docs/security.md) before deploying publicly. In short:
keys come only from environment variables, passwords and session tokens are
hashed, data is isolated per owner, uploads are size/type limited, the code
sandbox never executes arbitrary Python, and Demo mode makes no external calls.

## License

MIT © Omar Alshiba. See [LICENSE](LICENSE).
