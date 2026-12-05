C0 Inventario
[x] B0.1 Ejecutar C0: A.6 (metadatos de columnas y tablas `contacto_`), B.8 (conteos de faltantes por usuario), B.9 (grupos de nombre normalizado), C.10 (inventario del front) y C.11 (borrados Spring). Cierre: informe sin PII en `inventario-c0.md`
[x] B0.2 Decidir Alembic vs SQL: Alembic, que ya gobierna las migraciones del backend. Creados el tag `pre-crud-contacto` y la rama `migracion-crud-contacto`; se conserva el flujo XAMPP/MariaDB en localhost:3306.

C1 Caracterización
[x] B1.1 Fixture de integración H2 con dos usuarios y contactos sembrados
[ ] B1.2 Tests HTTP de CRUD contra Spring con BASE_URL parametrizable. Cierre: verde en Spring
[x] B1.3 Caracterización de IDOR en las 3 búsquedas: no se reprodujo fuga entre usuarios en el controlador actual
[ ] B1.4 Caracterización de normalizarTelefono (+57, 0057, espacios, prefijo 57 legítimo)

Avance C1: `ContactoCaracterizacionTest` pasa 4 pruebas con MockMvc/H2. El fixture de dos usuarios confirma aislamiento en listado, detalle y busquedas. B1.2 sigue pendiente porque pide ademas un cliente HTTP configurable por `BASE_URL`.

C2 Base
[ ] B2.1 Migración 1: índice único, telefono_norm, índice compuesto, con reversa. Cierre: probada en finapp_test (XAMPP, puerto 3306)
[ ] B2.2 Migración 2: 4 tablas, FKs, CHECKs, con reversa. Cierre: probada en finapp_test (XAMPP, puerto 3306)
[ ] B2.3 models, schemas (con faltante, motivosFaltante, tieneFoto, fotoVersion, sin idUsuario) y excepciones con código. Cierre: mypy limpio
[ ] B2.4 repository con _propios y usuario_id primero. Cierre: test de reflexión + semgrep
[ ] B2.5 Expresión SQL única de faltante y motivos, reutilizada en listados, conteos y búsquedas. Cierre: test con "", NULL, ---
[ ] B2.6 get_current_user_id compartido, api.py, import-linter. Cierre: fronteras impuestas
[ ] B2.7 Exportar OpenAPI versionado para los tipos del front

C3 CRUD y faltantes
[ ] B3.1 Tests primero: IDOR en cada ruta, 404 uniforme, 422 por origen e idUsuario. Cierre: rojos
[ ] B3.2 Servicio CRUD. origen lo fija el servidor. Alta con al menos un dato. Cierre: verde
[ ] B3.3 Listado sin faltantes, /faltantes, /resumen
[ ] B3.4 Búsquedas en SQL. Cierre: EXPLAIN usa el índice

C4 Importación y fusión
[ ] B4.1 Normalizadores de teléfono, nombre (NFKC, sin tildes) y correo
[ ] B4.2 Servicio de coincidencia R1 a R5 con confianza. Cierre: tests R1–R5
[ ] B4.3 Política de fusión sin pérdida de datos
[ ] B4.4 POST con fusión (200) y PUT 409 con confirmarFusion
[ ] B4.5 Parser CSV/XLSX con límites. Cierre: tests con archivos hostiles primero
[ ] B4.6 Previsualizar (sin escritura)
[ ] B4.7 Confirmar (revalida, GET_LOCK, idempotente). Cierre: reimportar no duplica
[ ] B4.8 /duplicados y /fusionar manual (bloquea si hay referencias externas según C0 A.5)
[ ] B4.9 DTO de notificación DUPLICADO_FUSIONADO y resumen de importación
[ ] B4.10 Rate limit por usuario tras RateLimitStore. Cierre: sin PII en logs

C5 Etiquetas y relaciones
[ ] B5.1 Enum de subtipos de sistema y su inverso
[ ] B5.2 Catálogo personalizado con sus límites. 409 con conteo si está en uso
[ ] B5.3 Aplicar y quitar etiquetas
[ ] B5.4 Relaciones con GET_LOCK, sin autovínculo ni repetidas, con vista inversa
[ ] B5.5 Extender la fusión: repuntar etiquetas y relaciones sin duplicar. Cierre: regresión de C4 en verde

C6 Foto
[ ] B6.1 Subida con validación y recodificación. Cierre: .svg, .gif animado y .exe renombrado rechazados
[ ] B6.2 Lectura con dueño verificado, ETag, nosniff
[ ] B6.3 Extender la fusión: conserva la foto del principal o la del otro

C7 Cierre
[ ] B7.1 Gates a mano: pytest, ruff, mypy, bandit, semgrep, gitleaks, pip-audit. Cierre: 0 fallos
[ ] B7.2 Tests de Spring y front en verde, auditoría, merge sin conflictos
[ ] B7.3 Retirar de Spring las 3 queries sin filtro de usuario
