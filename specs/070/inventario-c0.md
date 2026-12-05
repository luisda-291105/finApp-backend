# Inventario C0 — spec 070

Estado: C0.1 completada. Revisión estática y consultas de solo lectura completadas; no se copiaron nombres, teléfonos, correos ni IDs.

## A.6 — Esquema de base de datos

- MySQL de XAMPP está activo en `localhost:3306` (MariaDB 10.11.16). `finapp_test` no contiene la tabla `contacto`; el inventario se ejecutó sobre `finapp` en modo de solo lectura.
- `contacto` usa InnoDB. `id_contacto` y `id_usuario` son `VARCHAR(36) NOT NULL`, `utf8mb4`, collation `utf8mb4_general_ci`.
- `id_contacto` es la PK global. No hay índice único compuesto `(id_usuario, id_contacto)`. La FK `id_usuario -> usuario.id_usuario` tiene `ON DELETE RESTRICT` y `ON UPDATE RESTRICT`.
- No hay tablas con prefijo `contacto_` en la base consultada ni referencias a esas tablas en Java, migraciones Alembic o specs revisadas.

## B.8–B.9 — Conteos de datos

- Conteos de `finapp`, por usuario anonimizado. “Sin teléfono y correo” significa ambos vacíos/NULL; “ambos faltantes” combina esa condición con nombre vacío/NULL.

|Usuario|Contactos|Sin teléfono|Sin correo|Sin teléfono y correo|Nombre vacío/NULL|Cumple ambos criterios|
|---|---:|---:|---:|---:|---:|---:|
|Usuario#1|240|1|240|1|0|0|

- Para B.9, faltantes se calculó como nombre vacío/NULL **o** teléfono vacío/NULL, según el plan. Se normalizó nombre con `LOWER(TRIM(nombre))` bajo collation `utf8mb4_general_ci` (insensible a mayúsculas y tildes). Hubo 1 faltante con nombre no vacío, 0 grupos repetidos y tamaño máximo de grupo repetido 0 (máximo general 1).

## C.10 — Front

- La tarjeta de contacto muestra un avatar genérico (`UserRound`); no se observó carga de foto de contacto ni campo de foto en el DTO/control de formulario revisados.
- No se encontró UI de etiquetas o relaciones de contacto. El modal importa un icono `Tag`, pero no presenta una función de etiquetado.
- No se encontró un componente reutilizable de menú/submenú en la sección de contactos; las búsquedas de componentes de menú/contexto hallaron usos en almacenamiento, fuera de contactos.
- Cargo y empresa se editan en los formularios/modal y se muestran juntos en la tarjeta (`cargo · empresa`).

## C.11 — Borrados en Spring

- El borrado de contacto localizado es individual: `SContacto.eliminarPropio` busca por ID y usuario y luego llama `contactos.delete(...)`.
- No se encontraron `DELETE FROM contacto`, métodos `deleteBy...` de contactos ni borrados masivos/nativos explícitos en el código revisado.
- `SUsuario.eliminar` borra credenciales y después intenta `IUsuario.deleteById`; no limpia contactos explícitamente. Con la FK actual `contacto.id_usuario -> usuario.id_usuario` en `RESTRICT`, una cuenta con contactos no puede borrarse por ese flujo. La nueva migración debe decidir y probar cómo convivirá con esta FK.
