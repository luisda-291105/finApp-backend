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

`FINAPP_JWT_SECRET` must contain Base64 for at least 32 random bytes. Login issues `FINAPP_AUTH` access cookies and a path-limited `FINAPP_REFRESH` cookie. Refresh lifetime defaults to 1,800 seconds of inactivity, access lifetime to 900 seconds, and the family absolute limit to 28,800 seconds.

Ensure `usuario.activo` and `usuario.credential_version` exist before serving auth. On a database initialized by Spring's `sql/075_refresh_familias.sql`, that script already creates the compatible `refresh_familia` table, so mark the matching Alembic revision with `alembic stamp head`. On a Python-managed schema where the table does not exist, run `alembic upgrade head`. The app periodically deletes families past absolute expiration; configure the interval with `FINAPP_SESION_LIMPIEZA_INTERVALO_SECONDS`.

Session endpoints are `POST /usuario/refresh`, `POST /usuario/logout`, and `GET /usuario/activo`. Logout revokes the entire refresh family, and protected routes can import `usuario_actual` from `app.modules.auth.api`.

## CI

The `FastAPI quality gates` workflow runs Ruff, mypy, Bandit, pip-audit, Semgrep, import-linter, pytest, error-catalog consistency, Gitleaks, and Trivy. Repository branch protection requires the `Python quality gates` check.
