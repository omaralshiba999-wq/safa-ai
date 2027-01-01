# Deployment

Safa AI has two deployable pieces with different limits. Do not confuse them.

## 1. Static public demo (`site/`)

A single browser-only page: demo chat, calculator, and local text-file search.
Data stays in the visitor's browser. There are no accounts, no server memory,
no real model, and no OCR.

### Cloudflare Workers

`deploy/cloudflare/wrangler.toml` serves `site/` as Worker static assets:

```bash
cd deploy/cloudflare
npx wrangler deploy
```

The Worker name is `safa-ai-demo`; with `workers_dev = true` it is reachable
at `https://safa-ai-demo.<your-subdomain>.workers.dev`.
The current public demo is deployed at
<https://safa-ai-demo.omar-phone-finder.workers.dev> (verified 2027-01-01).

### GitHub Pages

`.github/workflows/pages.yml` publishes `site/` on pushes to `main`.
Enable Pages with **GitHub Actions** as the source in repository settings.
The demo then lives at `https://<owner>.github.io/safa-ai/`.

## 2. Full backend (FastAPI + SQLite)

### Docker (any host)

```bash
docker compose up --build
```

The image includes Tesseract (Arabic + English) for OCR and stores SQLite in
the `safa-data` volume. Set provider keys through the environment, never in
the image or repository.

### Render blueprint

`render.yaml` defines a free Docker web service with `/health` checks.
After importing the blueprint, set secrets in the Render dashboard:

- `OPENAI_COMPATIBLE_BASE_URL`, `OPENAI_COMPATIBLE_API_KEY`,
  `OPENAI_COMPATIBLE_MODELS` (optional real model)
- `SAFA_WEB_SEARCH_PROVIDER`, `SAFA_WEB_SEARCH_API_KEY` (optional)
- `SAFA_IMAGE_BASE_URL`, `SAFA_IMAGE_API_KEY`, `SAFA_IMAGE_MODEL` (optional)

Honest free-tier limits: the service sleeps when idle, and without a paid
persistent disk the SQLite database (accounts, conversations, documents) is
lost on redeploy/restart. For real use, attach a persistent disk and point
`SAFA_DB_PATH` at it, or move to Postgres.

## Environment checklist

| Variable | Purpose |
| --- | --- |
| `SAFA_DB_PATH` | SQLite location (persistent volume in production) |
| `SAFA_COOKIE_SECURE=true` | Required behind HTTPS |
| `OPENAI_COMPATIBLE_*` | Primary real-model provider and model list |
| `SAFA_PROVIDER_PROFILES_JSON` | Extra named providers (keys by env-var name) |
| `OLLAMA_*` | Local Ollama models |
| `SAFA_WEB_SEARCH_*` | Optional Brave/Tavily search |
| `SAFA_IMAGE_*` | Optional image generation |
| `SAFA_CORS_ORIGINS` | Only if a separate frontend origin calls the API |
