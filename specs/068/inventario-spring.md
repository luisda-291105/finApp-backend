# Inventario de auth en Spring

Estado observado el 2026-12-03 en la rama `migracion-login` (HEAD `56d8ea9`):

## Rutas de `CUsuario`

|Ruta|Método|Estado/uso observado|
|---|---|---|
|`/usuario/hay-registrados`|GET|Pública; el frontend la usa al iniciar|
|`/usuario/login`|POST|Login y cookie `FINAPP_AUTH` en el código de esta rama|
|`/usuario/admin-login`|POST|Acceso administrativo; excluido del corte FastAPI|
|`/usuario/logout`|POST|Revoca token y expira `FINAPP_AUTH` en esta rama|
|`/usuario/activo`|GET|Consulta usuario de sesión; el frontend lo usa|
|`/usuario`|POST|Registro; 201 al crear, 409 por duplicado, 400 por datos inválidos|
|`/usuario`|GET|Listado/consulta autenticada|
|`/usuario/id/{idUsuario}`|GET|Consulta autenticada|
|`/usuario/nombre/{nombre}`|GET|Consulta autenticada|
|`/usuario/{idUsuario}`|DELETE|Operación de usuario|
|`/usuario/{idUsuario}`|PUT|Actualización de usuario|

La rama `seguridad/refresh-tokens` existe local y en `origin`, pero no es la rama activa observada. Sus cambios descritos en `avances.md` son la línea base objetivo acordada para el diseño; no se deben atribuir al código de `migracion-login` hasta confirmar el build desplegado.

## Contrato confirmado en la rama activa

- Spring Boot `4.1.3`, Java `25`, Maven.
- Dependencias principales: Spring WebMVC, Spring Data JPA, MySQL Connector/J, springdoc OpenAPI 3.2.0, JJWT 0.12.6.
- `POST /usuario/login` emite `FINAPP_AUTH`; credenciales incorrectas son 401. Usuario inexistente puede producir aviso 200 (`NoSuchElementException`) y no incrementa el contador en esa rama.
- `POST /usuario/logout` revoca el token recibido y expira la cookie.
- No se encontró endpoint `/usuario/refresh` en el controlador activo.
- El registro devuelve `UsuarioDTO` con 201; duplicados devuelven 409 y mensaje explícito.

## Pendiente antes de caracterización/canary

El build actualmente desplegado no está identificado por los archivos de este repo. Hay que comparar su commit/imagen/configuración con `migracion-login` y `seguridad/refresh-tokens`; por eso el archivo exportado representa `migracion-login`, no necesariamente producción. La exportación se obtuvo desde Springdoc en runtime, con H2 efímero y un JWT temporal, sin conectarse a MySQL ni usar secretos productivos. Sin sesión, `/api-docs` devuelve la especificación pública reducida; con sesión devuelve la API completa.
