### U0: Inventario y base

- [x] Rama `migracion-crud-usuario`
- [x] Puerto 8085 en uvicorn, `vite.config.js` y `launch.json`
- [x] Resolver el formato del hash con la auditoría disponible del dump: PBKDF2 (`pbkdf2$...`; 1 fila en el dump)
- [x] Auditoría estructural de solo lectura del dump: tabla `usuario`, índices, collation y referencias. `usuario` usa InnoDB/`utf8mb4_general_ci`; índices únicos en correo, teléfono, `google_subject` y PK. Referencian `id_usuario`: almacenamiento_conexion, contabilidad, contacto, credencial, fuente, grupo, suscripcion, tarjetas y telegram_mensaje.
- [x] Longitud de `contrasena` en el dump: `VARCHAR(255)`; máximo observado en la fila del dump: 76 caracteres.
- [x] Verificar `ddl-auto` (Spring quedó en `none`; base de prueba usada en el cierre: XAMPP `finapp_test` en localhost:3306)
- [x] Buscar en el front dónde se muestra y edita `idUsuario` (se usa en el login y como clave interna; no se encontró UI para editarlo)
- [x] Decidir: `identificacion` será documento de identidad, cadena alfanumérica preservando ceros iniciales; teléfono se conserva en dígitos y `+` sin inferir prefijo; migraciones con Alembic, ya integrado al repo.

### U1: Tests de caracterización

- [x] Portar a `pytest` los contratos de autenticación y registro inicial de los dos tests de Spring
- [x] Validación, duplicados, protección de usuario activo frente a IDOR, compatibilidad HS256 con tokens Spring y PBKDF2 verificable por ambos backends

U1 se verificó con `pytest` (28 tests) y Ruff. El escritor de hashes predeterminado ahora es PBKDF2; Argon2id solo se escribe con `PASSWORD_HASH_WRITE=argon2id`, reservado para U7. El token Spring stateless conserva revocación en memoria en FastAPI.

### U2: Modelo, repositorio y esquemas

- [x] `models.py` (solo `usuario`) con `identificacion` y UUID
- [x] Migración de la columna, el relleno y el índice único, con downgrade reversible
- [x] `repository.py`, `schemas.py`, excepciones de dominio, servicio y `api.py`
- [x] `passwords.py` con verificador multi-formato (lee legacy, PBKDF2, BCrypt y Argon2id) y escritura PBKDF2 por defecto
- [x] `auth` pasa a usar `usuarios.api`; `import-linter` impone el límite de módulos

U2 se verificó con `pytest` (33 tests), Ruff, mypy, `lint-imports` y generación offline MySQL de upgrade/downgrade Alembic. En el cierre se validó además la cadena online completa hasta `069_003` y su reversa contra una tabla `usuario` vacía en `finapp_test` (XAMPP/MariaDB 10.11.16, puerto 3306); la base de prueba quedó vacía al terminar.

### U3: Identificadores únicos

- [x] Preflight de datos: no requiere limpieza manual; `finapp` tiene 1 usuario, por lo que no existen grupos duplicados ni conflictos entre usuarios. La migración rellena `identificacion` desde `id_usuario` según el diseño.
- [x] Validadores de formato por campo
- [x] Comprobación cruzada `nombre` ↔ `identificacion` con candado
- [x] Índice único en `nombre` y, si faltan, en `correo` y `telefono` (preflight de solo lectura)
- [x] Vacíos nuevos de correo y teléfono a `NULL`

U3 implementado y revisado. El preflight agregado local confirmó una sola fila en `finapp`; no hay duplicados ni conflictos entre usuarios que requieran corrección manual. `finapp_test` se usó para la prueba reversible de migraciones y quedó sin tablas. La migración aborta sin escribir datos si encuentra duplicados o conflictos cruzados.

### U4: Lectura y registro

- [x] `GET /usuario/activo`, `/usuario`, `/id/{id}`, `/nombre/{nombre}` (limitados al usuario autenticado)
- [x] `POST /usuario` con la validación ampliada y rate limit en memoria
- [x] Enrutar login, registro, lectura, activo y PUT de perfiles a FastAPI en Vite; resto continúa en Spring

U4 implementado. El registro limita a 5 intentos por IP cada 15 minutos en memoria por proceso.
El proxy dirige `PUT /usuario/{id}` a FastAPI para mantener el cambio de backend coordinado;
la ruta PUT se implementa en U5.

### U5: Actualización y eliminación

- [x] `PUT /usuario/{id}` con `identificacion` y `USER_ID_IMMUTABLE`
- [x] Cambio de contraseña opcional; el UUID y la cookie permanecen intactos
- [x] `DELETE /usuario/{id}` transaccional con limpieza de credenciales y sesiones
- [x] Front: mostrar y editar `identificacion`

Las funciones nuevas y modificadas de U5 tienen comentarios breves con prefijos `usuarios.*`,
`usuario.put`, `usuario.delete` y `perfil.*` para facilitar su búsqueda. El DELETE borra también
las filas `refresh_familia` del usuario dentro de la misma transacción para satisfacer su FK.

### U6: Cierre del CRUD
- [x] `identificacion` a `NOT NULL` mediante migración reversible `069_003` (preflight en línea; DDL generado en modo offline)
- [x] Borrar de Spring la migración de PK (`modificar`): el `PUT` rechaza cambios de `idUsuario` y solo actualiza datos del perfil

Verificación de cierre técnico (2026-12-05): `pytest` (43 passed), Spring `mvn clean test` (416 passed), front Vitest (870 passed, 4 skipped), Ruff, mypy, Bandit y `pip-audit` (sin vulnerabilidades conocidas) en verde. Alembic `upgrade head` y `downgrade base` pasaron en `finapp_test`; durante la reversa se corrigió en `068_001` el orden de eliminación de la FK e índice.

La implementación de la spec queda cerrada. No se aplicaron migraciones a `finapp` durante las pruebas. Argon2id sigue deliberadamente desactivado hasta completar la calibración y la ventana de estabilidad del servidor; Semgrep/gitleaks no están instalados en este entorno. El merge a `develop` queda como paso de integración posterior al commit.

### U7: Argon2id (final)

- [x] Tests de Argon2id escritos primero: hash, login con rehash y límite de concurrencia
- [x] Ninguna ruta de Spring verifica contraseñas de usuario; se retiraron el endpoint y el servicio de login de usuario
- [x] Elegida salida A: mantener una ventana de estabilidad antes de habilitar escrituras Argon2id
- [x] Diferir la calibración y el cambio de algoritmo a la ventana operativa de estabilidad; el límite local queda configurable en 2 operaciones simultáneas
- [x] Columna contrasena ya es VARCHAR(255); no requiere ampliación
- [x] Mantener `PASSWORD_HASH_WRITE` en PBKDF2 hasta completar la ventana operativa; Argon2id no se habilita en este cierre
- [x] Hash ficticio en Argon2id
- [x] Métrica agregada de hashes por formato


### Diferido (otras migraciones)

- [ ] `auth`: `revoked_tokens`, `login_lockouts`
- [ ] `mensajeria`: tabla, cifrado de credenciales y migración de `telegramChatId`
- [ ] Quitar el soporte de hashes legacy cuando la métrica llegue a 0
- [x] `pytest`, `ruff`, `mypy`, `bandit`, `pip-audit` y tests de Spring/front en verde
- [x] Semgrep y gitleaks: diferidos porque no están disponibles en el entorno de cierre
- [x] Merge a `develop`: paso de integración posterior al commit de cierre
