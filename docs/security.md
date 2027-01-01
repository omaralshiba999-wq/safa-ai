# Security notes

Safa AI v2 includes local accounts and per-user isolation, but it is still a
self-hosted application: the operator is responsible for HTTPS, backups,
host hardening, and provider choices.

## What is implemented

- Passwords are hashed with PBKDF2-HMAC-SHA256 (600,000 iterations, random
  salt). Session tokens are random and stored only as SHA-256 hashes.
- Session and guest cookies are HttpOnly and SameSite=Lax; set
  `SAFA_COOKIE_SECURE=true` behind HTTPS.
- Conversations, documents, and memories are owner-scoped in every query.
- API keys are read only from environment variables; provider profiles
  reference keys by env-var name. Never commit `.env` or real keys.
- Uploads are limited by size and extension; filenames are reduced to their
  basename. Extracted text and metadata are stored in SQLite; original files
  are not kept.
- The calculator and code sandbox interpret a bounded Python subset through
  an AST allow-list. There is no `eval`, `exec`, import, file, network, or
  attribute access, and step/loop/output limits apply.
- OCR runs a local Tesseract binary on the uploaded image in a temp
  directory; images are not sent to a third party.
- Basic in-process rate limiting on auth, chat, uploads, and tools, plus
  security headers (`nosniff`, frame denial, referrer and permissions policy).
- Demo mode and the static demo make no external network calls with user data.
  The static demo keeps its document in the visitor's browser localStorage.

## What leaves the server

Only when the operator configures them:

- OpenAI-compatible / Ollama providers receive the prompt, recent history,
  conversation summary, memory facts, and retrieved excerpts.
- Web search providers (Brave/Tavily) receive the search query.
- Image providers receive the image prompt.

Only configure endpoints you trust, and tell your users which ones are active.

## Before a public deployment

- Serve over HTTPS and set `SAFA_COOKIE_SECURE=true`.
- Put the app behind a reverse proxy with request-size limits and logs.
- Back up the SQLite volume; free-tier ephemeral disks lose accounts and data.
- Consider email verification, password reset, CAPTCHA, and audit logging.
- For multiple instances, move to Postgres and shared rate limiting; the
  built-in limiter and SQLite are single-instance designs.
