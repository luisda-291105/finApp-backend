# FastAPI migration scaffold

This repository keeps the existing Spring Boot service while the FastAPI service is introduced under `app/`.
The FastAPI service exposes `GET /health` and auth routes for login, registration, refresh, logout, active-user lookup, and registered-user state. It reads runtime settings from environment variables and emits JSON request logs with a validated `X-Request-ID`.

## Local run

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
uvicorn app.main:app --reload --host 127.0.0.1 --port 8085
```

Then open `http://localhost:8085/health` or `http://localhost:8085/docs`.

## Container

The FastAPI image runs as an unprivileged user. Set the runtime variables in `.env`, then run:

```sh
docker compose up --build -d
```

The image health check uses `/health`. Compose starts the API and the Nginx gateway. FastAPI auth requires `DATABASE_URL` pointing at the `usuario` table with the `activo` and `credential_version` columns from the refresh-token Spring baseline.

## Routing the authentication cut to FastAPI

Compose includes a local Nginx gateway at `127.0.0.1:${GATEWAY_PORT:-8081}`. It sends `POST /usuario/login`, refresh, logout, active-user, registered-user state, and `/health` to FastAPI; other routes, including registration for this cut, go to Spring. Set `SPRING_HOST` and `SPRING_PORT` to the current Spring origin. FastAPI trusts the gateway's Compose subnet in addition to `FINAPP_PROXIES_CONFIABLES`, so it can safely read the forwarded Cloudflare client IP.

Point the Cloudflare Tunnel origin at `http://127.0.0.1:8081` after setting `DATABASE_URL`, applying the auth migrations, and confirming `SPRING_HOST`/`SPRING_PORT`. The tunnel configuration is external to this repository, so changing the Compose gateway alone does not move live traffic.

`FINAPP_JWT_SECRET` must contain Base64 for at least 32 random bytes. Login issues `FINAPP_AUTH` access cookies and a path-limited `FINAPP_REFRESH` cookie. Refresh lifetime defaults to 1,800 seconds of inactivity, access lifetime to 900 seconds, and the family absolute limit to 28,800 seconds.

Ensure `usuario.activo` and `usuario.credential_version` exist before serving auth. On a database initialized by Spring's `sql/075_refresh_familias.sql`, first mark that existing table with `alembic stamp 068_001`, then run `alembic upgrade head` to create `login_lockouts`. On a Python-managed schema where `refresh_familia` does not exist, run `alembic upgrade head` directly. The app periodically deletes expired session families and lockout rows; configure the interval with `FINAPP_SESION_LIMPIEZA_INTERVALO_SECONDS`.

Session endpoints are `POST /usuario/refresh`, `POST /usuario/logout`, and `GET /usuario/activo`. Logout revokes the entire refresh family, and protected routes can import `usuario_actual` from `app.modules.auth.api`.

Registration is `POST /usuario`; it accepts the Spring user fields and returns `UsuarioDTO` with status 201. `PASSWORD_HASH_WRITE` defaults to `pbkdf2` for the transition. Set it to `argon2id` only after the Spring user-login route is retired, the Argon2id parameters are calibrated, and the test database is backed up and verified. The Nginx gateway sends registration and profile mutations to FastAPI. `GET /usuario/hay-registrados` returns `datos.hayUsuarios` for the web app's startup flow. Structured logs expose aggregate `password_hashes_by_format` counts and `legacy_passwords_remaining`; user rows and hashes are never logged. When the legacy count reaches zero, login disables plaintext, PBKDF2, and BCrypt verification for that process.

Argon2id operations are capped by `PASSWORD_HASH_MAX_CONCURRENCY` (default `2`) to bound simultaneous memory use. Calibrate this value and the Argon2id profile on the target host before enabling Argon2id writes.

Login throttling uses Alembic table `login_lockouts`. Lockouts apply to identifier+IP (5), identifier (20), and IP (30) failures per 15-minute window. Responses during lockout are `429` with `Retry-After`; durations step through 15 minutes, 30 minutes, 1 hour, and 24 hours. Forwarded IP headers are honored only when the direct peer is in `FINAPP_PROXIES_CONFIABLES`; configure only actual trusted Cloudflare Tunnel/proxy peers.

## CI

The `FastAPI quality gates` workflow runs Ruff, mypy, Bandit, pip-audit, Semgrep, import-linter, pytest, error-catalog consistency, Gitleaks, and Trivy. Repository branch protection requires the `Python quality gates` check.
