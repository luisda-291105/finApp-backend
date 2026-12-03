## 1. Alcance y decisiones tomadas

|Decisión|Valor|
|---|---|
|Arquitectura|Monolito modular: una app FastAPI, un contenedor, una BD MySQL|
|Tipo de migración|Cambio de tecnología (Spring Boot → FastAPI), sin Lambda|
|Estrategia|Strangler Fig: Spring sigue activo y se desvían las rutas de una en una|
|Primer corte de auth|Login, refresh, logout y `/usuario/activo` migran juntos; `/usuario/hay-registrados` también se conserva para el inicio del frontend|
|Registro|Se conserva el contrato actual durante la transición, incluido el 409 explícito por duplicado; el registro no se oculta en esta fase|
|Línea base|Contrato de `seguridad/refresh-tokens` (commit `4158464`), sujeto a confirmar qué build está desplegado antes del canary|
|Fuera del primer corte|Google, Facebook y otros accesos rápidos, Lambda, `/usuario/admin-login` (se queda en Spring)|
|Tabla `usuario`|La línea base de refresh añade `activo` y `credential_version`; confirmar esquema desplegado y migración antes del corte|

## 2. Estructura del código

```
app/
  modules/
    auth/
      router.py        # endpoints /usuario/*
      service.py       # lógica de login, sesión y bloqueo
      repository.py    # acceso a MySQL (SQLAlchemy 2.0, consultas parametrizadas)
      schemas.py       # Pydantic v2, extra="forbid"
      errors.py        # Enum único de errores
      passwords.py     # PBKDF2 (legacy) + Argon2id
      tokens.py        # emisión y validación del JWT
      api.py           # única interfaz pública que otros módulos pueden importar
  shared/              # config, cabeceras de seguridad, validación de Origin, manejo global de errores, logging
```

- Otros módulos solo importan `auth.api` (por ejemplo la dependencia `usuario_actual`).
- `import-linter` impone esa regla en CI.
- Cada módulo es dueño de sus tablas y nadie hace JOIN contra tablas ajenas.

## 3. Contrato objetivo que se conserva de Spring

|Elemento|Valor|
|---|---|
|Cookies|`FINAPP_AUTH` para access y `FINAPP_REFRESH` para refresh; HttpOnly, Secure, SameSite configurable; refresh con Path restringido a `/usuario/refresh`|
|JWT|HS256; `FINAPP_JWT_SECRET` se interpreta como Base64 y debe aportar al menos 256 bits|
|Claims|Access: `sub`, `jti`, `iat`, `exp`, `tipo=access`, `fam`, `expiraEn`; `actividad` es solo legado. Refresh nunca autentica rutas de datos|
|Duración|Access 15 min; refresh 30 min de inactividad, máximo absoluto 8 h|
|Renovación|`POST /usuario/refresh` rota el refresh; no se renueva en cada request protegida|
|Revocación|Logout revoca la familia refresh; `credential_version` invalida sesiones tras cambio de credenciales/desactivación|
|Respuesta|Respuestas de auth llevan `Cache-Control: no-store`|
|Login|`identificador` (id, correo, teléfono o nombre) y `contrasena`|
|Respuesta|`RespuestaModalDTO{tipo, mensaje, campo, datos}`|

Con el mismo secreto y los mismos claims, Spring y FastAPI aceptan el mismo token mientras conviven.

## 4. Endpoints

```
POST /usuario/login
POST /usuario/refresh
POST /usuario/logout
POST /usuario              (registro)
GET  /usuario/activo
GET  /usuario/hay-registrados
```

`/usuario/activo` y `/usuario/hay-registrados` se mantienen porque el frontend los consulta al iniciar. `/usuario/admin-login` permanece en Spring. El primer corte de tráfico debe enviar login, refresh, logout y activo al mismo backend.

## 5. Flujo de login

1. **Validar entrada.** Si hay campos vacíos o demasiado largos, responde 400 `VALIDATION_ERROR` sin sumar intentos.
2. **Comprobar bloqueo.** Si hay un reposo activo en cualquiera de las tres capas, responde 429 sin evaluar la contraseña, aunque sea la correcta.
3. **Buscar usuario** por id, correo, teléfono o nombre.
4. **Verificar hash siempre.** Si el usuario no existe, se verifica contra un hash ficticio para igualar el tiempo.
5. **Decidir:**
    - Éxito: limpia el contador de identificador + IP, emite la cookie y responde 200.
    - Cualquier fallo (contraseña, inexistente, inactivo, ambiguo): suma intento y responde 401 `AUTH_INVALID_CREDENTIALS`.
6. **Rehash.** Si el login fue exitoso y el hash es legacy (texto plano o PBKDF2), se migra a Argon2id.

## 6. Catálogo de errores

**Público (lo que viaja al cliente):**

|Situación|HTTP|Código|Mensaje|
|---|---|---|---|
|Contraseña incorrecta, no registrado, inactivo, ambiguo|401|`AUTH_INVALID_CREDENTIALS`|Credenciales incorrectas|
|Campos vacíos o inválidos|400|`VALIDATION_ERROR`|Completa los campos|
|Demasiados intentos|429|`AUTH_RATE_LIMITED`|Intenta más tarde|
|Sesión expirada|401|`AUTH_SESSION_EXPIRED`|Tu sesión ha expirado|
|Error interno|500|`INTERNAL_ERROR`|Ocurrió un error inesperado|

**Interno (solo log y manual):**

|Código público|Motivos internos|
|---|---|
|`AUTH_INVALID_CREDENTIALS`|`INVALID_PASSWORD`, `USER_NOT_FOUND`, `USER_INACTIVE`, `AMBIGUOUS_USER`|
|`VALIDATION_ERROR`|`IDENTIFIER_REQUIRED`, `PASSWORD_REQUIRED`, `IDENTIFIER_TOO_LONG`, `PASSWORD_TOO_LONG`|
|`AUTH_RATE_LIMITED`|`LOCK_IDENTIFIER_IP`, `LOCK_ACCOUNT`, `LOCK_IP`|
|`AUTH_SESSION_EXPIRED`|`INACTIVITY`, `ABSOLUTE_EXPIRATION`, `REVOKED`|
|`INTERNAL_ERROR`|Excepción no controlada, con traza solo en el log|

**Formato de respuesta:**

```json
{"tipo": "error", "mensaje": "Completa los campos",
 "datos": {"code": "VALIDATION_ERROR", "campos": ["identificador"], "request_id": "..."}}
```

- Un solo `Enum` es la fuente de verdad. De ahí salen respuestas, logs y `ERRORES.md`, generado por script.
- `AUTH_RATE_LIMITED` incluye la cabecera `Retry-After`.
- `INTERNAL_ERROR` nunca expone trazas y siempre devuelve el `request_id`.
- Toda sesión inválida responde 401 y expira la cookie con `Max-Age=0`.

## 7. Límite de intentos con periodo de reposo

El contador aplica a **todo identificador**, exista o no. Si solo corriera para cuentas reales, el 429 delataría qué cuentas existen.

|Capa|Clave|Umbral|Reposo|
|---|---|---|---|
|Identificador + IP|`hash(identificador) + IP`|5 fallos en 15 min|15 min|
|Cuenta (ataque distribuido)|`hash(identificador)`|20 fallos en 15 min|30 min|
|IP|IP real del cliente|30 fallos en 15 min|15 min|

- **Escalonado:** si se bloquea otra vez dentro de 24 h, el reposo sube a 15 min, 30 min, 1 h y 24 h como tope.
- Durante el reposo se rechaza todo, y los intentos hechos en ese lapso no lo extienden.
- El login exitoso limpia solo el contador de identificador + IP.
- Detrás de Cloudflare se lee `CF-Connecting-IP`, **solo si la petición viene de rangos de IP de Cloudflare**.
- Los umbrales son una propuesta inicial y se ajustan con datos reales.

## 8. Modelo de datos

|Tabla|Contenido|
|---|---|
|`usuario` (existente)|Conservar columnas base; la línea base de refresh agrega `activo` y `credential_version` y requiere migración compatible|
|`refresh_familia`|Hash SHA-256 del refresh, rotación, detección de reuso y revocación familiar; confirmar columnas exactas contra la migración Spring|
|`revoked_tokens(jti, exp)`|No es autoridad de sesión en el modelo refresh; decidir si se conserva para invalidar access antes de implementar persistencia|
|`login_lockouts(scope, key_hash, failures, window_start, locked_until, lock_level)`|Estado del límite de intentos. El identificador se guarda como hash|

Una tarea periódica dentro de la app borra lo vencido. La lógica va detrás de interfaces de almacenamiento para poder cambiar el almacén sin tocar auth. La línea base actual usa familias refresh y cuenta fallos incluso para identificadores inexistentes; las tres capas de rate limit de esta spec son una mejora nueva y se validarán sin romper el contrato uniforme.

## 9. Contraseñas

- Verificación del hash actual: `hashlib.pbkdf2_hmac` (formato `pbkdf2$...`, 210.000 iteraciones, sal de 16 bytes, 256 bits). El formato exacto se confirma con `SVerificadorContrasena.java`.
- Contraseñas legacy en texto plano: se aceptan con `hmac.compare_digest` y se rehashean al primer login exitoso. Se mide cuántas quedan y se elimina el soporte al llegar a 0.
- Hash nuevo: Argon2id con `pwdlib[argon2]`.
- Contraseña máxima de 128 caracteres para evitar DoS con hashes enormes.

## 10. Seguridad

|Punto|Implementación|
|---|---|
|SQL injection|SQLAlchemy con consultas parametrizadas y regla de Semgrep que prohíbe f-strings en SQL|
|Enumeración de cuentas|Mismo status, código, mensaje y tiempo en los cuatro fallos de credenciales|
|Registro|Durante la transición conserva el 409 explícito por duplicado según la decisión aprobada en avances; revisar el ocultamiento antes del corte público|
|Cabeceras|HSTS, CSP, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`|
|CSRF|Validación de Origin/Referer en POST/PUT/PATCH/DELETE, con login y registro exentos como hoy|
|Cookies|HttpOnly, Secure, SameSite. `Lax` si front y API comparten dominio `luisda.org`; `None` solo si son sitios distintos|
|Cloudflare|WAF, rate limiting por ruta, y el servidor solo acepta tráfico de Cloudflare|
|Vulnerabilidades|Renovate o Dependabot, `pip-audit` y `trivy` bloqueando el merge si hay críticas|
|Secretos|Secrets Manager en AWS, `.env` fuera del repo en local, `gitleaks` en CI|
|Cookies de terceros o analíticas|Consentimiento explícito previo. La cookie de sesión es técnica y no lo requiere|

## 11. Tests (primero los tests, luego el código)

**Caracterización contra Spring (congelan el comportamiento actual):**

1. Login válido con cada identificador (id, correo, teléfono, nombre): cookie con atributos y claims exactos.
2. Contraseña incorrecta: 401.
3. Cookie con inactividad mayor a 30 min: 401 y cookie expirada.
4. Token pasada la expiración absoluta de 8 h: 401.
5. Request activa: cookie renovada sin mover la expiración absoluta.
6. Logout: `jti` revocado y `Max-Age=0`.
7. **Token de Spring validado por FastAPI y viceversa** (el más importante).
8. Contraseña legacy en texto plano: entra y queda rehasheada.

**TDD (comportamiento nuevo):**

1. Los cuatro fallos de credenciales dan la misma respuesta y el mismo tiempo, con tolerancia.
2. Cada motivo interno queda en el log con su `request_id`.
3. Usuario inactivo con contraseña correcta: 401 uniforme, con `USER_INACTIVE` en el log.
4. Un identificador inexistente se bloquea igual que uno existente al sexto intento.
5. Durante el reposo, la contraseña correcta recibe 429 con `Retry-After`.
6. Al terminar el reposo, el login vuelve a funcionar.
7. El segundo bloqueo dentro de 24 h dura más, y los intentos en reposo no lo extienden.
8. El éxito limpia solo identificador + IP.
9. Los 400 no suman intentos.
10. Las tres variantes de sesión expirada dan el mismo código público.
11. `INTERNAL_ERROR` no expone trazas.
12. Cada fila del Enum aparece en `ERRORES.md`.
13. `import-linter` falla si otro módulo importa algo interno de `auth`.

Schemathesis corre contra el OpenAPI para casos borde de validación.

## 12. Quality gates y despliegue

**Antes del merge:**

- 0 tests fallidos y 0 conflictos en git.
- Trunk-based con ramas cortas y rama protegida.
- Checks obligatorios: `ruff`, `mypy`, `bandit`, `pip-audit`, `semgrep`, `gitleaks`, `trivy`, `import-linter`.
- Auditoría externa con MCP en el PR.

**Camino a producción:**

1. Tests en CI.
2. Servidor físico (Docker Compose, mismo contenedor que irá a AWS).
3. AWS con canary (5 % → 25 % → 100 %).
4. Rollback inmediato devolviendo la ruta a Spring en el proxy.

**Regla de convivencia:** mientras los dos backends estén vivos, el login se enruta a uno solo a la vez, porque cada uno cuenta intentos por separado.

## 13. Fases

|Fase|Contenido|
|---|---|
|0|Esqueleto del monolito, Dockerfile, CI, hello world de punta a punta (tests, auditoría, local, AWS, rollback) y observabilidad mínima (logs estructurados con `request_id`)|
|1|Tests de caracterización contra Spring|
|2|Módulo auth: login, JWT, cookie, errores y manual|
|3|Sesión refresh rotativa, logout y persistencia/revocación de familias|
|4|Límite de intentos con reposo (`login_lockouts`)|
|5|Registro y rehash de contraseñas|
|6|Seguridad: cabeceras, Origin, Cloudflare, auditoría externa|
|7|Canary: login enrutado a FastAPI por porcentajes|

## 14. Pendientes que bloquean decisiones

|Pendiente|Qué decide|
|---|---|
|Build desplegado y esquema de producción|Comparar commit/imagen, contrato de sesión y migraciones antes de la caracterización y el canary|
|Migración de `refresh_familia`|Verificar columnas, índices, gracia de rotación y compatibilidad con la rama `seguridad/refresh-tokens`|
|OpenAPI de runtime|Exportar desde el build verificado y compararlo con la especificación generada por FastAPI|
|Escalado en AWS|La persistencia MySQL para refresh y rate limit es obligatoria al correr más de una instancia|
