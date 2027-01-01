# Contributing

Thanks for helping improve Safa AI.

## Development setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
uvicorn app.main:app --reload
```

## Guidelines

- Keep the Arabic-first experience intact, including RTL layout.
- Add or update tests for behavior changes.
- Do not commit API keys, `.env`, local databases, or uploaded documents.
- Prefer small, readable modules over large framework abstractions.
- Document any new provider, tool, or data flow in `docs/`.
