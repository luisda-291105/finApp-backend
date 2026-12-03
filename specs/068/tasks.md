## Fase 0: Base del proyecto

- [x] Inventario del Spring Boot (`/usuario/*`, dependencias y diferencias entre ramas) — `inventario-spring.md`; falta verificar esquema y build desplegado
- [x] Exportar OpenAPI completo de Spring desde la rama `migracion-login` — `openapi-spring-migracion-login.json` (128 rutas); falta cotejarlo con el build desplegado
- [x] Repo con `app/modules/auth/` y `app/shared/`
- [x] Dockerfile y `docker-compose.yml`
- [x] Configuración por entorno (`.env`, `.env.example`)
- [x] CI: `ruff`, `mypy`, `bandit`, `pip-audit`, `semgrep`, `gitleaks`, `trivy`, `import-linter`
- [x] Rama protegida con PR y checks obligatorios
- [x] Logs estructurados con `request_id`

## Fase 1: Tests de caracterización contra Spring

- [x] Login válido con id, correo, teléfono y nombre (caracterizado en `migracion-login`)
- [x] Contraseña incorrecta: 401 (caracterizado en `migracion-login`)
- [x] Inactividad mayor a 30 min: 401 y cookie expirada (caracterizado en `migracion-login`)
- [x] Expiración absoluta de 8 h: 401 (caracterizado en `migracion-login`)
- [x] Request activa: cookie renovada sin mover la expiración absoluta (caracterizado en `migracion-login`)
- [x] Logout: `jti` revocado y `Max-Age=0` (caracterizado en `migracion-login`)
- [x] Contraseña legacy: entra y se rehashea (caracterizado en `migracion-login`)
- [ ] Token de Spring validado por FastAPI y viceversa (pendiente: FastAPI emite access pero aún no valida tokens; validar ambos sentidos al implementar `usuario_actual` y confirmar línea base Spring)

## Fase 2: Login, JWT y errores

- [x] Tests: los cuatro fallos de credenciales, misma respuesta y tiempo dentro de tolerancia
- [x] Enum único de errores (público e interno)
- [x] Manejador global de errores y formato `RespuestaModalDTO`
- [x] Schemas Pydantic con `extra="forbid"` y límites de longitud
- [x] Verificador de hash (PBKDF2 y legacy)
- [x] Hash ficticio Argon2id si el usuario no existe
- [x] JWT HS256 y cookie `FINAPP_AUTH`
- [x] `POST /usuario/login`
- [x] Script que genera `ERRORES.md`

## Fase 3: Sesión y logout

- [x] Tabla `refresh_familia` compatible con SQL 075 de Spring (Alembic); deny-list `revoked_tokens` reemplazada por revocación de familia consultada por `usuario_actual`
- [x] Dependencia `usuario_actual` en `auth/api.py`
- [x] Renovación deslizante (30 min, tope 8 h, rotación y gracia de 15 s)
- [x] `AUTH_SESSION_EXPIRED` con sus tres motivos y cookies `Max-Age=0`
- [x] `POST /usuario/logout`
- [x] Tarea periódica de limpieza de familias vencidas
- [x] `POST /usuario/refresh` y `GET /usuario/activo`

## Fase 4: Límite de intentos

- [x] Tabla `login_lockouts` (Alembic)
- [x] Interfaz `RateLimitStore` e implementación MySQL
- [x] Tres capas: identificador + IP, cuenta, IP
- [x] Reposo escalonado (15 min, 30 min, 1 h, 24 h)
- [x] 429 con `Retry-After` durante el reposo
- [x] `CF-Connecting-IP` solo si el peer inmediato es un proxy confiable configurado
- [ ] Tests: inexistente bloqueado igual, reposo no se extiende, éxito limpia solo identificador + IP

## Fase 5: Registro y contraseñas

- [x] `POST /usuario` con DTO compatible y 409 explícito durante la transición (decisión aprobada en avances)
- [x] Rehash a Argon2id en login exitoso
- [x] Metrica estructurada de contrasenas legacy restantes
- [x] Desactivar soporte legacy automáticamente cuando el contador llegue a 0

## Fase 6: Seguridad

- [ ] Middleware de cabeceras de seguridad
- [ ] Validación de Origin/Referer
- [ ] Cloudflare: WAF y rate limiting por ruta
- [ ] Servidor acepta solo tráfico de Cloudflare
- [ ] Renovate o Dependabot
- [ ] Schemathesis contra el OpenAPI
- [ ] Auditoría externa con MCP
- [ ] 0 vulnerabilidades críticas

## Fase 7: Producción controlada

- [ ] Proxy que reparte rutas entre Spring y FastAPI
- [ ] Pruebas en el servidor físico
- [ ] Canary en AWS: 5 % → 25 % → 100 %
- [ ] Login enrutado a un solo backend a la vez
- [ ] Prueba de rollback antes del 100 %
