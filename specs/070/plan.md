## Definiciones que rigen todo el plan

- **Faltante:** contacto al que le falta el **nombre** o el **teléfono**. El correo no cuenta. Es un estado calculado (`nombre` vacío o `telefono_norm` nulo), nunca una columna.
- **Sin ningún dato** (nombre, teléfono y correo vacíos): error. No se crea el contacto.
- **Google:** todo lo relacionado queda en otra migración. `importar-google` se queda en Spring.
**1. Base de datos.** Solo la tabla `contacto` y tablas nuevas del módulo. Las migraciones se gestionan con Alembic; cada cambio lleva reversa y se prueba primero en `finapp_test` de XAMPP/MariaDB (`localhost:3306`). No hay Docker en este entorno.

|Objeto|Detalle|
|---|---|
|`contacto`|Índice único `(usuario_id, id_contacto)`, columna generada `telefono_norm`, índice `(usuario_id, telefono_norm)`. Sin únicos en teléfono ni correo|
|`contacto_foto`|PK `id_contacto`, `usuario_id`, `mime`, `ancho`, `alto`, `bytes`, `sha256`, `actualizada`|
|`contacto_etiqueta_catalogo`|Etiquetas personalizadas. Único `(usuario_id, categoria, nombre_norm)`|
|`contacto_etiqueta`|Etiqueta aplicada: `subtipo` de sistema o `id_etiqueta`|
|`contacto_relacion`|`id_origen`, `id_destino`, categoría, subtipo o `id_etiqueta`. CHECK `id_origen <> id_destino`|
|FKs|Compuesta `(usuario_id, id_contacto)` con `ON DELETE CASCADE`. `id_etiqueta` con `RESTRICT`|

**2. Seguridad.** Ninguna consulta sin `usuario_id`: nace de `_propios(usuario_id)`, es el primer parámetro de todo método público, y las escrituras llevan `WHERE id AND usuario_id` con comprobación de `rowcount`. El `usuario_id` sale siempre del JWT. Ajeno e inexistente dan 404. Schemas con `extra="forbid"`, y `origen` e `idUsuario` en el body dan 422. Los logs llevan solo ids, criterios y conteos.

**3. Búsquedas.** Se hacen en SQL con `contains` autoescapado, término de 2 a 100 caracteres, límite 50 (máx. 200) y orden estable. Incluyen faltantes con la marca.

**4. Duplicados y fusión** (siempre dentro del mismo usuario).

|Regla|Condición|Acción|
|---|---|---|
|R1|Mismo teléfono normalizado y mismo apellido o nombre|Fusiona y notifica (confianza alta)|
|R2|Mismo teléfono, nombres distintos|Fusiona y notifica como "revisar". En la previsualización se puede "mantener separado"|
|R3|Mismo correo|Fusiona y notifica|
|R4|Faltantes con igual nombre|Nunca fusiona. Solo sugiere, la fusión es manual|
|R5|Coincide con 2 o más contactos|No crea ni fusiona, notifica con los ids|

Política de fusión: se conserva el existente, se rellenan sus vacíos y los conflictos van en la notificación. `origen` no cambia. Nunca se fusionan automáticamente dos contactos vinculados entre sí. Los duplicados ya existentes en la BD solo se fusionan por petición explícita.

**5. Importación CSV/Excel** (sin estado y sin guardar el archivo).

- **Previsualizar:** no escribe. Devuelve por fila `crear`, `fusionar con`, `sin cambios`, `ambiguo`, `error` y la marca de faltante con su motivo.
- **Confirmar:** revalida todo en el servidor, con `GET_LOCK` por usuario. Es idempotente y los duplicados que aparezcan en ese instante se omiten y se reportan.
- **Límites:** 2 MB, 1000 filas, solo `.csv` y `.xlsx`, validado por contenido. `openpyxl` en `read_only` y `data_only`, con tope de hojas y de tamaño descomprimido. CSV con `utf-8-sig` y fallback a `latin-1`, delimitador `,` o `;`.
- **Columnas permitidas:** nombre, teléfono, correo, notas, cargo, empresa. El resto se ignora y se informa. Fórmulas (`= + - @`) marcadas y neutralizadas. Etiquetas, relaciones y foto no se importan.

**6. Etiquetas y relaciones.** Categorías Romance, Familia (padre, madre, hermano/a, hijo/a, abuelo/a, tío/a, primo/a, Otro…), Compañero (trabajo, estudio, Otro…) y Otro (personalizadas). Nombre personalizado de 2 a 40 caracteres, único ignorando tildes y mayúsculas, máximo 100 por usuario y 10 por contacto. Una relación es una sola fila ("destino es _subtipo_ de origen") y el inverso se deriva. Sin autovínculo ni par repetido en ningún sentido, máximo 50 por contacto. Todo es manual.

**7. Foto.** JPEG, PNG o WebP, ≤ 2 MB. Se valida por contenido (Pillow), con tope de píxeles. Siempre se recodifica a máx. 512 px (elimina EXIF y polyglots), fuera del event loop y con semáforo. Lectura con dueño verificado, `ETag` = sha256, `Cache-Control: private` y `nosniff`.

**8. Endpoints.** Las rutas literales van antes que las de `{id}`.

|Fase|Endpoints|
|---|---|
|C3|`GET /contacto` (sin faltantes), `/contacto/faltantes`, `/contacto/resumen`, `/contacto/id/{id}`, POST, PUT, DELETE, `/contacto/nombre`, `/nota`, `/telefono`|
|C4|`POST /contacto/importar/previsualizar` y `/confirmar`, `GET /contacto/duplicados`, `POST /contacto/fusionar`. `POST` con fusión responde 200 con `fusionado: true`. `PUT` a un teléfono ya usado responde 409 `TELEFONO_DUPLICADO`, y con `?confirmarFusion=true` fusiona|
|C5|Catálogo de etiquetas (GET, POST, PATCH, DELETE), `POST` y `DELETE /contacto/{id}/etiquetas`, `GET`, `POST` y `DELETE /contacto/{id}/relaciones`|
|C6|`PUT`, `GET` y `DELETE /contacto/{id}/foto`|

**9. Cierre del inventario C0 (solo conteos; nunca registrar PII).** En XAMPP/MariaDB `localhost:3306`, verificar tipo, charset, collation y motor de `contacto.id_contacto` y `contacto.usuario_id`; inventariar tablas existentes cuyo nombre empiece por `contacto_`; calcular por usuario los conteos de contactos sin teléfono ni correo, con nombre vacío/NULL y que cumplan ambas condiciones; y agrupar los faltantes por nombre normalizado, informando solo número de grupos y tamaño máximo. Registrar también el inventario del front (avatar/foto, etiquetas/relaciones, menú reutilizable, cargo/empresa) y cualquier borrado masivo o SQL nativo de contactos en Spring. No exportar nombres, teléfonos, correos ni identificadores reales.

