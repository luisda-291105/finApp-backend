# FastAPI migration scaffold

This repository keeps the existing Spring Boot service while the FastAPI service is introduced under `app/`.
The initial FastAPI slice exposes `GET /health`, reads runtime settings from environment variables, and emits JSON request logs with a validated `X-Request-ID`.

## Local run

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
uvicorn app.main:app --reload
```

Then open `http://localhost:8000/health` or `http://localhost:8000/docs`.

## Container

The FastAPI image runs as an unprivileged user. Set the runtime variables in `.env`, then run:

```sh
docker compose up --build -d
```

The image health check uses `/health`. The current compose file starts only the API; it will connect to MySQL after the auth repository is implemented. Supply `DATABASE_URL` then.

## CI

The `FastAPI quality gates` workflow runs Ruff, mypy, Bandit, pip-audit, Semgrep, import-linter, pytest, Gitleaks, and Trivy. Repository branch protection must require the `Python quality gates` check.
