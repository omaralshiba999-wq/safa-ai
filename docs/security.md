# Security notes

Safa AI is an MVP intended for local or trusted-network use.

- API keys are read only from environment variables; never commit `.env`.
- Uploads are limited by size and extension (`.txt`, `.md`, `.markdown`, `.pdf`).
- Uploaded filenames are reduced to their basename before storage.
- The calculator parses arithmetic with Python's AST and an operator allow-list; it never uses `eval`.
- There is no shell, code-execution, or arbitrary URL-fetching tool.
- Conversations and extracted document text are stored in a local SQLite database.
- The demo provider makes no external network calls.
- OpenAI-compatible and Ollama providers send the prompt, recent history, and retrieved excerpts to the configured endpoint. Only configure endpoints you trust.

Before exposing Safa AI publicly, add authentication, per-user data isolation, rate limiting, HTTPS, audit logging, and a reviewed data-retention policy.
