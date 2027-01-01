# Changelog

## 2.0.0 — 2027-01-01

### Added
- Local accounts (register/login/logout) with PBKDF2 password hashing,
  hashed session tokens, guest workspaces, guest-data claiming, and strict
  per-owner isolation of conversations, documents, and memories.
- Streaming chat over Server-Sent Events for Demo, OpenAI-compatible, and
  Ollama providers; provider/model selection in the UI; multiple models and
  extra named provider profiles via environment variables.
- Personal memory: manual facts, reviewable chat-extracted facts, rolling
  conversation summaries, and memory recall in Demo mode.
- Document support for DOCX, XLSX, CSV, and images with local Tesseract OCR
  (explicit `ocr_unavailable` state when Tesseract is absent), plus
  extractive summarization and document comparison.
- Arabic-normalized hybrid retrieval (TF-IDF + keyword/phrase boosting).
- Tools: bounded safe Python-subset sandbox, optional Brave/Tavily web
  search, optional OpenAI-compatible image generation, and browser voice
  input/output — external tools report clearly when unconfigured.
- Polished Arabic RTL UI: dark/light themes, conversation search/rename/
  delete, copy/speak/feedback, document selection, memory panel, tools
  panel, loading/error states, responsive mobile sidebar.
- Browser-only static public demo in `site/`, Cloudflare Worker config,
  GitHub Pages workflow, Render blueprint, and deployment documentation.
- Expanded test suite (auth isolation, streaming, formats, sandbox escapes,
  honest unconfigured tools) and CI with Tesseract and frontend syntax check.
- Docker image now includes Tesseract Arabic/English OCR data and honors
  the platform `PORT`.

### Changed
- v1 SQLite databases migrate in place; legacy rows belong to `guest:legacy`.
- Demo replies are clearer about being a local deterministic engine, not a
  language model.

## 0.1.0 — 2027-01-01

- Initial MVP: Arabic RTL chat, Demo/OpenAI-compatible/Ollama providers,
  SQLite conversations, TXT/Markdown/PDF document search with citations,
  safe calculator/time tools, Docker, CI, and tests.
