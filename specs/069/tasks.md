### U0: Inventario y base

- [x] Rama `migracion-crud-usuario`
- [x] Puerto 8085 en uvicorn, `vite.config.js` y `launch.json`
- [x] Resolver el formato del hash con la auditoría disponible del dump: PBKDF2 (`pbkdf2$...`; 1 fila en el dump)
- [x] Auditoría estructural de solo lectura del dump: tabla `usuario`, índices, collation y referencias. `usuario` usa InnoDB/`utf8mb4_general_ci`; índices únicos en correo, teléfono, `google_subject` y PK. Referencian `id_usuario`: almacenamiento_conexion, contabilidad, contacto, credencial, fuente, grupo, suscripcion, tarjetas y telegram_mensaje.
- [x] Longitud de `contrasena` en el dump: `VARCHAR(255)`; máximo observado en la fila del dump: 76 caracteres.
- [x] Verificar `ddl-auto` (Spring quedó en `none`; base local de pruebas por defecto en 3307)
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

U2 se verificó con `pytest` (33 tests), Ruff, mypy, `lint-imports` y generación offline MySQL de upgrade/downgrade Alembic. La migración todavía no se aplicó a MySQL porque el contenedor `db-test` no está disponible.

### U3: Identificadores únicos

- [ ] Limpieza aprobada fila por fila
- [x] Validadores de formato por campo
- [x] Comprobación cruzada `nombre` ↔ `identificacion` con candado
- [x] Índice único en `nombre` y, si faltan, en `correo` y `telefono` (preflight de solo lectura)
- [x] Vacíos nuevos de correo y teléfono a `NULL`

U3 implementado en código. La limpieza de datos existentes sigue pendiente: requiere ejecutar
`scripts/audit_usuario_u3.py` en la base local 3307, revisar y aprobar cada fila antes de corregirla.
La migración aborta sin escribir datos si encuentra duplicados o conflictos cruzados.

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

- [ ] `pytest`, `ruff`, `mypy`, `bandit`, `semgrep`, `gitleaks` y tests de Spring en verde
- [ ] Merge a `develop` sin conflictos
- [ ] `identificacion` a `NOT NULL`
- [ ] Borrar de Spring la migración de PK (`modificar`)

### U7: Argon2id (final)

- [] Tests de Argon2id escritos primero
- [ ] Comprobar que ninguna ruta de Spring verifica contraseñas de `usuario`
- [ ] Decidir la salida A (ventana de estabilidad) o B (soporte Argon2id en Spring)
- [ ] Calibrar parámetros y límite de concurrencia en el servidor
- [ ] Ampliar `contrasena` a `VARCHAR(255)` si hace falta, con reversa
- [ ] Respaldo y prueba completa en la base de pruebas (3307)
- [ ] Encender `PASSWORD_HASH_WRITE=argon2id`: registro, cambio de contraseña y rehash en login
- [ ] Hash ficticio en Argon2id
- [ ] Métrica de hashes por formato
- [ ] `pytest`, `ruff`, `mypy`, `bandit`, `semgrep`, `gitleaks` en verde y merge a `develop`

### Diferido (otras migraciones)

- [ ] `auth`: `revoked_tokens`, `login_lockouts`
- [ ] `mensajeria`: tabla, cifrado de credenciales y migración de `telegramChatId`
- [ ] Quitar el soporte de hashes legacy cuando la métrica llegue a 0
