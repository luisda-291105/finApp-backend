# FastAPI migration scaffold

This repository keeps the existing Spring Boot service while the FastAPI service is introduced under `app/`.
The FastAPI service exposes `GET /health` and the first auth route, `POST /usuario/login`. It reads runtime settings from environment variables and emits JSON request logs with a validated `X-Request-ID`.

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

The image health check uses `/health`. The compose file starts only the API. Login requires `DATABASE_URL` pointing at the `usuario` table with the `activo` and `credential_version` columns from the refresh-token Spring baseline.

`FINAPP_JWT_SECRET` must contain Base64 for at least 32 random bytes. Access cookies use `FINAPP_JWT_COOKIE_SECURE` and `FINAPP_JWT_COOKIE_SAME_SITE`; the access lifetime defaults to 900 seconds and the absolute session limit to 28,800 seconds.

## CI

The `FastAPI quality gates` workflow runs Ruff, mypy, Bandit, pip-audit, Semgrep, import-linter, pytest, error-catalog consistency, Gitleaks, and Trivy. Repository branch protection requires the `Python quality gates` check.
