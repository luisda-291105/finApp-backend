# 067 — Integración con Google Calendar

## Estado

Propuesta.

## Contexto

FinApp permite al usuario conectar cuentas de Google (Gmail) para revisar correos y detectar movimientos financieros. Hoy no existe integración con Google Calendar, por lo que el usuario no puede consultar ni administrar eventos de su calendario desde la aplicación. Se requiere agregar una sección de calendario que permita conectar una cuenta de Google, listar calendarios disponibles y crear, consultar, editar y eliminar eventos, manteniendo el mismo modelo de conexión OAuth y aislamiento por usuario que ya usa Gmail.

## Objetivo

Integrar FinApp con Google Calendar para que el usuario autorizado pueda vincular su cuenta de Google, consultar sus calendarios y eventos, y gestionar eventos desde la aplicación, sin exponer tokens de autorización ni datos de otros usuarios.

## Alcance

- Generar la URL de autorización de Google OAuth con los alcances (scopes) de Google Calendar.
- Recibir el callback de autorización, canjear el código por tokens y almacenarlos asociados al usuario y a la cuenta de Google.
- Renovación automática de tokens de acceso usando el token de actualización (refresh token).
- Listar los calendarios accesibles de la cuenta conectada.
- Consultar eventos de uno o varios calendarios dentro de un rango de fechas.
- Crear, editar y eliminar eventos en un calendario de la cuenta conectada.
- Consultar disponibilidad (free/busy) de calendarios en un intervalo de tiempo.
- Consultar el estado de conexión de la cuenta de Google Calendar y desconectarla.
- Aislamiento estricto: cada conexión, token y evento se asocia al usuario propietario; ningún endpoint revela datos de otra cuenta.
- Manejo de errores de Google (cuotas, tokens expirados, permisos revocados) sin bloquear otras cuentas.

Fuera de alcance: sincronización bidireccional automática con eventos locales de FinApp, invitaciones de calendario, compartición de calendarios entre usuarios de FinApp, notificaciones push de Google Calendar, y proveedores de calendario distintos de Google.

## Requisitos funcionales

### RF-01. Conexión de cuenta de Google

El sistema debe permitir al usuario autenticado iniciar la conexión de su cuenta de Google para Google Calendar. La operación debe generar una URL de autorización de Google con los scopes `https://www.googleapis.com/auth/calendar` y `https://www.googleapis.com/auth/calendar.events`, redirigiendo al usuario para que consienta el acceso.

### RF-02. Callback de autorización y canje de tokens

El sistema debe exponer un endpoint de callback que reciba el código de autorización de Google, validar el parámetro `state` para proteger contra CSRF, canjear el código por tokens de acceso y actualización en `https://oauth2.googleapis.com/token`, y almacenarlos asociados al usuario autenticado y al identificador de cuenta de Google. No se deben almacenar contraseñas de Google ni cuerpos completos de respuesta.

### RF-03. Renovación de token de acceso

Cuando un token de acceso esté expirado o por expirar, el sistema debe obtener uno nuevo automáticamente usando el token de actualización almacenado, sin intervención del usuario. Si el token de actualización es inválido o fue revocado, el sistema debe marcar la cuenta como desconectada y requerir una nueva autorización.

### RF-04. Listado de calendarios

El sistema debe permitir consultar los calendarios accesibles de la cuenta de Google conectada, devolviendo como mínimo el identificador de calendario, nombre, descripción, zona horaria y si es el calendario principal.

### RF-05. Consulta de eventos

El sistema debe permitir consultar eventos de un calendario dentro de un rango de fechas de inicio y fin, devolviendo como mínimo identificador del evento, título, descripción, fecha y hora de inicio y fin, zona horaria, estado, creador, organizador, asistentes y enlace de HTML del evento. Debe admitir paginación mediante `pageToken` de Google Calendar.

### RF-06. Creación de eventos

El usuario autenticado debe poder crear un evento en un calendario propio, especificando título, descripción, fecha y hora de inicio y fin, zona horaria y asistentes opcionales. El sistema debe devolver el evento creado con los datos asignados por Google Calendar.

### RF-07. Edición de eventos

El usuario autenticado debe poder actualizar un evento propio de un calendario conectado, modificando al menos título, descripción, fechas, hora y asistentes. La edición no debe permitir cambiar la propiedad del calendario ni suplantar eventos de otra cuenta.

### RF-08. Eliminación de eventos

El usuario autenticado debe poder eliminar un evento propio de un calendario conectado. Un evento eliminado no debe seguir consultarse. La eliminación de un evento ajeno o inexistente debe responder como no encontrado.

### RF-09. Consulta de disponibilidad (free/busy)

El sistema debe permitir consultar la disponibilidad de uno o varios calendarios en un intervalo de tiempo, devolviendo los períodos ocupados para cada calendario consultado.

### RF-10. Estado y desconexión de cuenta

El sistema debe permitir consultar el estado de conexión de Google Calendar del usuario (conectado, desconectado, error de autenticación, cuenta asociada y última sincronización). El usuario debe poder desconectar su cuenta, revocando el acceso y eliminando los tokens almacenados de forma local.

### RF-11. Aislamiento por usuario y cuenta

Toda operación de Google Calendar debe asociarse al usuario autenticado. Ningún endpoint debe permitir leer, crear, editar ni eliminar eventos de otra cuenta de Google ni de otro usuario de FinApp, aunque se conozcan identificadores internos. Las respuestas de recursos ajenos deben ser indistinguibles de los de recursos inexistentes.

### RF-12. Manejo de errores de Google

Errores de cuota, límite de velocidad, token expirado, permisos revocados o calendario no accesible deben manejarse de forma controlada, devolviendo un error resumido sin exponer tokens ni detalles internos, y sin bloquear las operaciones de otros usuarios.

## Requisitos no funcionales

- Almacenar el token de acceso y el token de actualización cifrados en reposo, nunca en texto plano ni en registros operativos.
- No enviar tokens de Google al cliente excepto el resultado de la conexión (estado, correo asociado, identificador de cuenta).
- Validar el parámetro `state` en el callback de OAuth para prevenir CSRF.
- Limitar el tamaño y la cantidad de resultados de eventos para respetar las cuotas de Google Calendar.
- Aplicar autorización por propietario en todas las operaciones de calendario.
- Mantener la operación segura ante reinicios del backend y reintentos del cliente.
- Conservar trazabilidad suficiente para diagnóstico sin registrar cuerpos completos, tokens ni datos sensibles de eventos.

## Criterios de aceptación

1. Un usuario autenticado puede solicitar la URL de autorización de Google Calendar y recibe una URL válida de Google con los scopes de calendario.
2. Tras el consentimiento en Google, el callback canjea el código por tokens y queda la cuenta conectada asociada al usuario.
3. Un token de acceso expirado se renueva automáticamente con el refresh token antes de una consulta a Google Calendar.
4. El usuario puede listar sus calendarios conectados y ver nombre, identificador, zona horaria y si es el principal.
5. El usuario puede consultar eventos de un calendario en un rango de fechas con paginación.
6. El usuario puede crear, editar y eliminar eventos en su propio calendario, y las operaciones reflejan los cambios en Google Calendar.
7. Un evento eliminado deja de aparecer en las consultas y no es recuperable por ese endpoint.
8. La consulta de disponibilidad devuelve los períodos ocupados de los calendarios solicitados en el intervalo indicado.
9. Las operaciones sobre eventos de otra cuenta o de otro usuario responden como no encontrados, sin revelar su existencia.
10. Al desconectar la cuenta, los tokens almacenados se eliminan y el estado pasa a desconectado.
11. Los errores de cuota o token revocado de Google devuelven un error controlado sin exponer tokens ni detalles internos.
12. Los registros operativos no contienen tokens de acceso, refresh tokens ni cuerpos completos de eventos.

## Supuestos y decisiones pendientes

- Se reutiliza la infraestructura OAuth de Google ya configurada para Gmail (client ID, client secret y URIs de redirección).
- La decisión exacta de si los eventos de Google Calendar se reflejan como movimientos contables en FinApp se definirá durante el diseño técnico o en una versión posterior.
- No se incluye notificaciones push de Google Calendar ni sincronización automática bidireccional en esta versión.
- Los scopes exactos y la posibilidad de usar `calendar.readonly` solo para consulta se confirmarán en el diseño técnico según los permisos mínimos necesarios.
- La política de retención y limpieza de tokens al eliminar una cuenta de usuario se ajustará a las reglas de ciclo de vida vigentes de FinApp.
