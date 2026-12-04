# Plan de migración de usuario: versión completa con Argon2id

## Cambios respecto a la versión anterior

|Cambio|Detalle|
|---|---|
|Argon2id entra al alcance|Queda como **fase final (U7)**, después del cierre del CRUD (U6)|
|Solo se toca `usuario.contrasena`|Está dentro de la tabla `usuario`, así que respeta la regla de base de datos|
|Lectura antes que escritura|El verificador multi-formato (lee Argon2id) se escribe desde U2. **Escribir** Argon2id se activa recién en U7, con un interruptor (`PASSWORD_HASH_WRITE=argon2id`), apagado por defecto|
|Punto de no retorno|Una vez que un usuario tiene hash Argon2id, **Spring no puede verificar su contraseña**. Por eso U7 solo arranca cuando ninguna ruta de Spring verifica contraseñas (ver sección 9)|

## 1. Regla de base de datos

**Solo se toca la tabla `usuario`, y solo lo que esta migración necesita.**

|Permitido|Fuera de alcance|
|---|---|
|Columna nueva `usuario.identificacion`|`mensajeria_conexion` y migrar `telegramChatId`|
|Índices únicos en `usuario` (`identificacion`, `nombre`, y `correo`/`telefono` si faltan)|`revoked_tokens` y `login_lockouts`|
|Limpieza de datos solo en `usuario`, fila por fila y con tu aprobación|Contactos, contabilidad, credenciales, correos y demás tablas|
|`identificacion` a `NOT NULL` al final|Columnas de Telegram y `googleSubject` (intactas)|
|**`usuario.contrasena`: rehash a Argon2id al login exitoso, y ampliar la columna solo si el hash no cabe**|Cambios de FK o `ON DELETE` en otras tablas|
|Consultas de solo lectura (`SHOW CREATE TABLE`, auditorías, mapa de FK)|Revocación de tokens en BD|
|`DELETE` que borra credenciales y luego el usuario, igual que Spring||

- Cada cambio de esquema lleva su script de reversa y se prueba primero en la base de pruebas.
- Alembic crea `alembic_version`. Si no quieres ni eso, la migración se entrega como script SQL versionado.
- El logout y el rate limit de registro siguen **en memoria**, como hoy, detrás de interfaces (`RateLimitStore`, `TokenDenyList`).

## 2. Alcance y entorno

|Entra|Sale por ahora|
|---|---|
|Entorno local con tres puertos|nginx, Docker de despliegue, AWS, Cloudflare, canary|
|Reparto de rutas con el proxy de Vite|CI en la nube (los gates se corren a mano)|
|Todo el backend a Python, módulo por módulo|`mensajeria`, revocación de tokens en BD|
|Del modelo hasta el CRUD de usuario, **y Argon2id al final**|`/usuario/admin-login` (se queda en Spring)|

|Servicio|Puerto|Nota|
|---|---|---|
|Vite|5173||
|Spring|8081|En el servidor ya lo usa `finapp-backend`. Para pruebas allí, usa otro (por ejemplo 8087)|
|FastAPI|**8085**|`--host 127.0.0.1`|
|MySQL de pruebas|**3307**|Contenedor `mysql:8.4` aparte|

El 3306 del servidor es la MariaDB de Nextcloud. `finapp-db-1` no publica puertos y **no se usa para pruebas**. Spring y FastAPI apuntan a la base de pruebas mientras migras.

**Archivos a actualizar por el puerto:** `vite.config.js`, `.vscode/launch.json`, el comando de uvicorn y el `DATABASE_URL`.

**Cierre previo, en orden:**

1. Commit en backend y front.
2. Tests completos (`pytest`, `ruff`, `mypy`, `bandit`, `gitleaks`, Spring, front).
3. Push.
4. Merge a `develop`, trayendo primero `develop` a la rama (0 conflictos).
5. Tests en `develop` y tag `pre-crud-usuario`.
6. Rama `migracion-crud-usuario`.

## 3. Arquitectura

- Monolito modular FastAPI y un solo MySQL.
- El módulo `usuarios` es dueño de la tabla `usuario`. `auth` usa `usuarios.api` (`buscar_por_identificador`, `actualizar_hash`) e `import-linter` impone la regla.
- Capas: `models.py` → `repository.py` → `schemas.py` (`extra="forbid"`) → `service.py` (excepciones de dominio con código) → `api.py` → `router.py`.
- `models.py` mapea solo `usuario`.
- Hibernate en `ddl-auto=none` o `validate`.
- `passwords.py` (en `usuarios`) concentra todo el manejo de hashes: verificación multi-formato, política de escritura y rehash.

## 4. Entidad `usuario`

|Columna|Rol|Único|Cambia|
|---|---|---|---|
|`idUsuario`|PK interna, UUID generado por el servidor, `sub` del JWT, FK de otras tablas|Sí|Nunca|
|`identificacion` (nueva)|Identificador de login que el usuario ve y edita|Sí|Si no está en uso|
|`nombre`|Identificador de login, obligatorio|**Sí (nuevo índice)**|Sí|
|`correo`|Identificador de login, opcional|Sí (ya lo es en Spring)|Sí|
|`telefono`|Identificador de login, opcional|Sí (ya lo es en Spring)|Sí|
|`contrasena`|Hash, write-only. **Pasa a Argon2id en U7**|No|Sí|
|`fechaCreacion`, `googleSubject`|Solo lectura||No|
|`telegramChatId`, `telegramUsername`|Intactas: no se leen ni escriben desde FastAPI||No|

## 5. Unicidad de los cuatro identificadores

El índice único por columna no impide cruces entre columnas, así que se combinan tres mecanismos:

1. **Separación por formato**, para que no puedan chocar:

|Campo|Formato|
|---|---|
|`correo`|Contiene `@`|
|`telefono`|Solo dígitos y `+`, 7 a 15 dígitos|
|`nombre`|Sin `@` y sin forma de teléfono|
|`identificacion`|Sin `@`, sin forma de teléfono y sin formato UUID|

2. **Comprobación cruzada** `nombre` ↔ `identificacion` en el servicio, dentro de la transacción y con `GET_LOCK`. Los valores de un mismo usuario sí pueden coincidir entre sí.
3. **Índice único por columna** como garantía final.

**Reglas de comparación:**

- **Collation:** `utf8mb4_0900_ai_ci` ya ignora mayúsculas y tildes. Si alguna columna es `_bin` o `_cs`, "Ana" y "ana" no chocarían, y hay que verificarlo.
- **Normalización:** `nombre` con NFKC y espacios recortados y colapsados. Correo en minúsculas.
- **Vacío es nulo:** `""` en `correo` o `telefono` se guarda como `NULL`, porque MySQL permite varios `NULL` pero no varios `''`.
- **Consecuencia:** dos personas no pueden llamarse igual. Si algún día el nombre real debe repetirse, se separa un `nombre_visible` de un `nombre_usuario` único.

## 6. Validación de registro

|Campo|Obligatorio|Reglas|
|---|---|---|
|`identificacion`|Sí|`A-Za-z0-9._-`, 3 a 50 caracteres, sin `@` ni espacios, sin distinguir mayúsculas, no UUID, sin palabras reservadas|
|`nombre`|Sí|3 a 50 caracteres, sin `@`, sin forma de teléfono|
|`correo`|No|`EmailStr`, minúsculas, máximo 254|
|`telefono`|No|Solo dígitos y `+`, 7 a 15 dígitos|
|`contrasena`|Sí|8 a 128 caracteres, no solo espacios. Si el hash vigente es BCrypt, el máximo real es 72 bytes hasta U7|

- La respuesta lista todos los campos inválidos o repetidos a la vez.
- **Errores 409 con `campo`:** `IDENTIFICATION_TAKEN`, `NAME_TAKEN`, `EMAIL_TAKEN`, `PHONE_TAKEN`. Cambiar el `idUsuario` responde 422 `USER_ID_IMMUTABLE`.
- El registro dice qué campo está repetido y se protege con rate limit `registro:<ip>`. El login mantiene `AUTH_INVALID_CREDENTIALS` uniforme.

## 7. Login y endpoints

Se inicia sesión con `identificacion`, `correo`, `telefono` o `nombre`. El `idUsuario` UUID **no** es identificador de login, pero la clave `idUsuario` del body se acepta como alias para no romper al front. La búsqueda es una sola consulta parametrizada que devuelve a lo sumo una fila. `AMBIGUOUS_USER` queda como defensa para datos antiguos.

|Endpoint|Auth|Regla|
|---|---|---|
|`GET /usuario/hay-registrados`|No|Solo si el front la usa|
|`POST /usuario`|No|Rate limit por IP, validación ampliada, UUID generado por el servidor|
|`GET /usuario/activo`|Sí|El id sale del JWT|
|`GET /usuario`|Sí|Solo al usuario actual (un test confirma que no es IDOR)|
|`GET /usuario/id/{id}`|Sí|Solo si `id == sub`|
|`GET /usuario/nombre/{nombre}`|Sí|Solo si el resultado incluye al usuario actual|
|`PUT /usuario/{id}`|Sí|`{id}` debe ser el `sub`. El body usa `identificacion`. Sin cambio de cookie|
|`DELETE /usuario/{id}`|Sí|Solo la propia cuenta. Borra credenciales y luego el usuario, en una transacción|

`UsuarioDTO` y `UsuarioActivoDTO` ganan `identificacion` y siguen devolviendo `idUsuario`. **Proxy de Vite:** `login`, `registro`, `activo` y `PUT` pasan a FastAPI **a la vez**. Si no, Spring crearía usuarios sin `identificacion` o no encontraría usuarios con UUID. Las demás rutas se activan una por una con sus tests en verde.

## 8. Seguridad

- **IDOR:** el id sale siempre del JWT, nunca del body ni de la URL.
- **Mass assignment:** nunca se aceptan `idUsuario`, `googleSubject`, campos de Telegram ni `fechaCreacion`.
- **Contraseña:** write-only, nunca en respuestas ni logs. El cambio exige la actual. Los hashes tampoco se imprimen en reportes ni auditorías.
- **Hash hasta U7:** el formato que Spring pueda verificar (BCrypt o PBKDF2, por confirmar).
- **Eliminación:** reproduce el comportamiento actual de Spring. El `idUsuario` borrado no se reasigna.
- **Riesgo aceptado:** correo sin verificar. Alguien puede registrar el correo de otra persona y bloquearle ese identificador.
- **Exposición del servidor:** adminer (8086), code-server (8083), btop (7681) y wg-easy (51821) están en `0.0.0.0`. Conviene enlazarlos a `127.0.0.1` o dejarlos tras el túnel con autenticación.

## 9. Argon2id (fase final, U7)

### Estrategia

|Etapa|Qué pasa con los hashes|
|---|---|
|**U2 a U6**|El verificador **lee** todos los formatos: texto plano legacy, PBKDF2 (`pbkdf2$...`), BCrypt y Argon2id. **Escribe** el formato que Spring entiende. Interruptor apagado|
|**U7**|Interruptor encendido: registro, cambio de contraseña y login exitoso escriben **Argon2id**|
|**Después**|Métrica de hashes por formato. Se quita el soporte legacy cuando llegue a 0 (decisión aparte)|

### Condiciones para encender el interruptor (todas)

1. U6 cerrada y mergeada, con los tests en verde.
2. **Ninguna ruta de Spring verifica contraseñas de `usuario`.** Se comprueba con:
    
    ```bash
    grep -rn "SVerificadorContrasena\|PasswordEncoder\|autenticar(" src/main --include=*.java
    ```
    
    Solo debe quedar `admin-login`, que usa credenciales del `.env` y no la tabla.
3. Respaldo de la base de pruebas, y la prueba completa corrida en ella primero.
4. Si el hash de la columna no cabe, `contrasena` se amplía a `VARCHAR(255)`, con reversa. Un hash Argon2id mide unos 100 caracteres; un BCrypt, 60.

**Sin vuelta atrás hacia el login de Spring.** Después de encender el interruptor, un usuario que ya inició sesión tiene Argon2id y Spring no lo reconoce. Apagar el interruptor detiene los rehashes nuevos, pero no revierte los ya hechos. Dos salidas, a decidir antes de encender:

|Opción|Implica|
|---|---|
|**A (recomendada)**|Esperar una ventana de estabilidad con FastAPI como único login, y recién entonces encender. El rollback hacia Spring ya no se usa|
|**B**|Agregar soporte Argon2id a Spring (`Argon2PasswordEncoder` de Spring Security Crypto, que requiere BouncyCastle). Es un cambio de código en Spring que hoy está fuera de alcance|

### Implementación

- Librería: `pwdlib[argon2]` con `Argon2Hasher` para escribir, más verificadores para BCrypt (`pwdlib[bcrypt]`) y un verificador propio de PBKDF2 con `hashlib.pbkdf2_hmac` y `hmac.compare_digest`.
- **Parámetros:** valores por defecto de `pwdlib` y `argon2-cffi` (perfil de baja memoria de RFC 9106), calibrados en el servidor para unos 100 a 250 ms por hash.
- **Rehash en el login exitoso:** es el único momento en que hay contraseña en claro. Se actualiza con condición optimista (`UPDATE ... WHERE id_usuario = ? AND contrasena = <hash viejo>`), para no pisar un cambio de contraseña simultáneo. Si el rehash falla, el login **no falla**: se registra y se reintenta en el siguiente.
- **Cambio de contraseña y registro:** siempre escriben Argon2id cuando el interruptor está encendido.
- **Hash ficticio:** pasa a ser Argon2id con los mismos parámetros, para que el login de un usuario inexistente tarde lo mismo.
- **Recursos:** cada hash usa unos 64 MiB. Se ejecuta fuera del event loop (endpoint `def` o hilo aparte) y con un semáforo que limita los hashes simultáneos, para que una ráfaga de logins no agote la memoria del servidor. El rate limit ayuda como segunda barrera.
- **Sin truncado a 72 bytes:** Argon2id no lo tiene. El máximo de 128 caracteres se mantiene. Para verificar hashes BCrypt viejos se reproduce exactamente lo que hace Spring con contraseñas largas, y un test lo confirma.

### Auditoría de solo lectura (sin mostrar hashes)

```sql
SELECT CASE
         WHEN contrasena LIKE '$argon2id$%' THEN 'argon2id'
         WHEN contrasena LIKE '$2%'         THEN 'bcrypt'
         WHEN contrasena LIKE 'pbkdf2$%'    THEN 'pbkdf2'
         ELSE 'legacy/otro' END AS formato,
       COUNT(*) AS total,
       MAX(CHAR_LENGTH(contrasena)) AS longitud_maxima
FROM usuario GROUP BY formato;

SELECT column_type FROM information_schema.columns
WHERE table_schema = DATABASE() AND table_name = 'usuario' AND column_name = 'contrasena';
```

Los usuarios que no inician sesión conservan su hash antiguo hasta que lo hagan. Eso es esperado: no se puede re-hashear sin la contraseña en claro.

## 10. Migración de la tabla `usuario` (base de pruebas primero)

1. Respaldo.
2. **Solo lectura:** `SHOW INDEX`, collation, nombres repetidos, nombres con `@` o forma de teléfono, cruces entre columnas, cadenas vacías, ids con formato UUID, y la auditoría de formatos de hash.
3. `ALTER TABLE usuario ADD identificacion VARCHAR(50) NULL`.
4. Rellenar con `idUsuario`: `UPDATE usuario SET identificacion = id_usuario WHERE identificacion IS NULL`.
5. Limpieza de conflictos y de `''` a `NULL`: lista fila por fila (id, valor, propuesta) **sin ejecutar nada hasta que apruebes cada cambio**.
6. Índices únicos: `nombre`, `identificacion` y, si faltan, `correo` y `telefono`. Cada uno con su reversa.
7. Al final de U6, cuando Spring deje de insertar usuarios, `identificacion` pasa a `NOT NULL`.
8. En U7, si hace falta, ampliar `contrasena` a `VARCHAR(255)`.

Los usuarios existentes conservan su `idUsuario`, así que no se reescribe ninguna FK y las sesiones siguen válidas. Solo los nuevos tienen UUID. Si algunos ids actuales ya son UUID, su `identificacion` copiada sería ilegible, y hay que decidir si se les pide elegir otra.

## 11. Tests (primero los tests)

**Caracterización contra Spring** (se portan `CUsuarioAutenticacionCaracterizacionTest` y `CUsuarioRegistroInicialTest`):

- Mensaje y status exactos de cada duplicado y validación.
- La contraseña y el correo no salen en ninguna respuesta.
- `GET /usuario` con dos usuarios.
- Hash escrito por FastAPI verificable por Spring, y viceversa (válido hasta U7).
- Token de Spring válido en FastAPI.

**Comportamiento nuevo (U1 a U6):**

1. `idUsuario` nuevo es UUID del servidor, y uno enviado en el registro se rechaza.
2. Login con cada una de las cuatro columnas devuelve al mismo usuario. Con el UUID, falla.
3. `nombre`, `correo` o `telefono` repetidos (ignorando mayúsculas y tildes): 409 con su código.
4. `nombre` igual a la `identificacion` de otro usuario: 409.
5. `nombre` o `identificacion` con `@` o con forma de teléfono: 400.
6. `"Ana"` y `"ana "` son el mismo valor.
7. Dos usuarios sin correo ni teléfono: ambos `NULL`. `""` se guarda como `NULL`.
8. Cambiar `identificacion` a una libre: 200, con `idUsuario` y cookie intactos.
9. El `PUT` a un valor propio no da error, y a uno de otro usuario da 409 con el `campo` correcto.
10. Formato UUID y palabras reservadas: 400.
11. Dos registros simultáneos con el mismo valor: solo uno gana.
12. Usuarios migrados: `identificacion == idUsuario` y el login funciona.
13. Usuario A no puede leer, modificar ni borrar a B.
14. `DELETE` no deja huérfanos.
15. **Ningún código ni test de FastAPI escribe fuera de `usuario`, salvo el borrado de credenciales del `DELETE`.**

**Argon2id (U7):**

1. Con el interruptor apagado, ningún camino escribe Argon2id.
2. Login correcto con hash legacy, PBKDF2 y BCrypt: entra y la columna queda con `$argon2id$`.
3. Contraseña incorrecta: el hash no cambia.
4. El rehash usa condición optimista: un cambio de contraseña simultáneo no queda pisado.
5. Si el rehash falla, el login igual responde 200 y se registra el fallo.
6. Registro y cambio de contraseña escriben Argon2id con el interruptor encendido.
7. Si cambian los parámetros, `check_needs_rehash` provoca un nuevo rehash.
8. Contraseñas de más de 72 bytes funcionan completas, y el máximo de 128 sigue vigente.
9. Los tiempos de login (usuario inexistente, contraseña incorrecta, usuario con hash legacy) quedan dentro de una tolerancia.
10. Una ráfaga de logins simultáneos no supera el límite de memoria (semáforo).
11. El hash nunca aparece en logs ni respuestas.
12. La columna `contrasena` acepta la longitud máxima del hash.
13. La métrica de formatos cuenta bien cada prefijo.

## 12.  Dependencias con `auth`

- `usuario_actual` es requisito de todo lo autenticado. El registro y los tests de U1 pueden empezar antes.
- El JWT no cambia (`sub` = `idUsuario`, HS256 con el mismo secreto), así que Argon2id no afecta a las sesiones activas.
- El front renueva la sesión con un `POST` a `RUTA_REFRESH` tras un 401. Esa ruta debe existir en FastAPI antes de activar `activo`.
- El login debe estar en `RUTAS_SIN_RENOVACION` del front. Si no, cada contraseña incorrecta cuenta doble en el rate limit.
- Con la deny-list en memoria, un logout en un backend no revoca el token en el otro. Es el mismo hueco que existe hoy y se cierra en la migración de `auth`.
- El rehash a Argon2id, que estaba en la Fase 5 del plan de `auth`, pasa a esta migración.

## 13. Decisiones pendientes

|Pendiente|Decide|
|---|---|
|¿`identificacion` es un nombre de usuario libre o una cédula?|Formato, privacidad (Ley 1581) y reglas de reservadas y mayúsculas|
|¿BCrypt o PBKDF2 hoy?|Qué verificadores se escriben y cómo se escribe el hash hasta U7|
|¿Salida A o B para Argon2id?|Si se espera una ventana de estabilidad o se agrega soporte en Spring|
|¿Alembic o script SQL versionado?|Si se crea `alembic_version`|
|¿Teléfono a E.164 con `+57`?|Cambia los datos de `usuario` que Spring busca con `findByTelefono`|
|¿`GET /usuario` expone a otros usuarios hoy?|Si es IDOR que se corrige o comportamiento a conservar|
|¿Ruta real de `RUTA_REFRESH` y uso de `hay-registrados`?|Si entran al alcance|
|Resultado de las auditorías de solo lectura|Cuánta limpieza de datos hay y si `contrasena` necesita ampliarse|

La primera decisión sigue cambiando más el diseño: ¿`identificacion` es un nombre de usuario libre o un documento de identidad?  : es un documento de identidad 