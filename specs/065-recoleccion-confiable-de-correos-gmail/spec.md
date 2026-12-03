# 065 — Recolección confiable de correos Gmail

## Estado

Propuesta.

## Contexto

FinApp recolecta mensajes de cuentas Gmail conectadas para mostrar correos y detectar movimientos, suscripciones y alertas. La recolección combina una carga inicial paginada, notificaciones Gmail mediante Pub/Sub, consulta incremental del historial y un sondeo periódico de respaldo. Los mensajes y notificaciones se ponen en una cola persistida antes de descargarse y guardarse.

El flujo debe tolerar entregas repetidas, interrupciones, cuotas y errores temporales de Google sin perder mensajes ni adelantar el cursor de sincronización más allá de lo que el sistema ha puesto a salvo. El usuario necesita conocer si su cuenta está al día o requiere atención.

## Objetivo

Hacer la recolección de correos Gmail completa, idempotente, recuperable y observable, manteniendo aislados los datos de cada cuenta y respetando los permisos y la retención configurados.

## Alcance

- Mejorar la carga inicial, la sincronización incremental y la recuperación cuando el historial de Gmail ya no está disponible.
- Asegurar el procesamiento durable e idempotente de notificaciones y mensajes pendientes.
- Evitar que fallos de una cuenta detengan la recolección de otras cuentas.
- Exponer el estado y los errores de sincronización por cuenta para que el cliente pueda informar al usuario.
- Mantener la integración actual con Pub/Sub y el sondeo periódico como mecanismos complementarios.

Fuera de alcance: cambiar la interfaz de conexión OAuth, añadir proveedores distintos de Gmail o modificar cómo se clasifican y contabilizan los movimientos extraídos de los mensajes.

## Requisitos funcionales

### RF-01. Carga inicial paginada

Al conectar una cuenta, el sistema debe recolectar todos los mensajes que coincidan con los criterios vigentes de interés y retención, recorriendo todas las páginas de Gmail. Un error en una página debe dejar la sincronización reintentable y no marcar la carga como completada.

### RF-02. Sincronización incremental

El sistema debe usar el cursor de historial de Gmail para identificar mensajes añadidos o modificados y eliminar de la caché local los mensajes que Gmail informa como eliminados. Debe recorrer todas las páginas del historial antes de confirmar el avance del cursor.

### RF-03. Recuperación de cursor inválido

Si Gmail rechaza el cursor porque expiró o dejó de ser válido, el sistema debe iniciar una nueva carga de recuperación dentro de la ventana de retención y establecer un cursor válido. La recuperación debe ser idempotente y no crear duplicados.

### RF-04. Webhook de Pub/Sub

El webhook debe validar la identidad y audiencia OIDC, validar el contenido de la notificación y persistir el trabajo antes de responder que fue aceptado. Notificaciones repetidas deben poder recibirse sin duplicar resultados ni causar pérdida de trabajo.

### RF-05. Cola durable e idempotencia

La cola debe persistir tanto notificaciones de historial como identificadores individuales de mensajes. La identidad de un mensaje debe ser única por cuenta Gmail. Reprocesar una entrada no debe duplicar filas locales ni efectos posteriores. Una notificación debe poder expandirse a mensajes individuales sin perderse si el proceso se interrumpe durante la expansión.

### RF-06. Reintentos y recuperación

Los errores transitorios de red, cuota y disponibilidad de Google deben reintentarse con espera progresiva y límite configurable o claramente definido. Las entradas abandonadas en estado de procesamiento deben volver a estar disponibles. Los errores permanentes o los intentos agotados deben quedar visibles para diagnóstico y recuperación, sin bloquear otras entradas.

### RF-07. Progreso confirmado

El cursor de historial y la marca de última sincronización solo deben avanzar cuando los mensajes identificados por esa sincronización hayan quedado registrados de forma durable en la cola o procesados. Un fallo parcial no debe ocultar trabajo pendiente ni reportar falsamente que la cuenta está al día.

### RF-08. Aislamiento y permisos

Cada mensaje, entrada de cola, cursor y estado debe asociarse a su cuenta Gmail y usuario propietario. Ningún endpoint de consulta debe revelar el estado, mensajes ni errores de otra cuenta. Una cuenta desconectada o eliminada no debe seguir generando trabajo procesable.

### RF-09. Estado por cuenta

El sistema debe permitir consultar, como mínimo, la fecha del último avance confirmado, la fecha de expiración del watch, el volumen pendiente y en procesamiento, el volumen en error terminal y el último error resumido. El estado debe distinguir entre sincronización en curso, al día y con error que requiere atención.

### RF-10. Retención y privacidad

La recolección debe respetar la ventana de retención existente. Los errores y registros operativos no deben incluir cuerpos completos, tokens OAuth ni datos sensibles innecesarios. Al desconectar o eliminar una cuenta se deben retirar sus entradas pendientes conforme a las reglas de ciclo de vida de la cuenta.

## Requisitos no funcionales

- Procesar cada cuenta y mensaje de forma aislada para que un fallo no detenga el resto de la cola.
- Limitar el trabajo concurrente y el tamaño de lotes para respetar las cuotas de Gmail y la capacidad del backend.
- Mantener paginación segura: detectar tokens repetidos y evitar ciclos infinitos.
- Hacer que la operación sea segura ante reinicios del backend y entregas al menos una vez de Pub/Sub.
- Conservar trazabilidad por cuenta y entrada con identificadores internos, sin registrar contenido privado del correo.

## Criterios de aceptación

1. Una carga inicial con varias páginas encola todos los mensajes coincidentes; un error intermedio permite reanudar o repetir la carga sin duplicados.
2. Una notificación repetida de Pub/Sub no duplica mensajes ni causa que se omitan mensajes nuevos.
3. Una sincronización incremental con varias páginas de historial encola todos los mensajes añadidos o modificados y elimina los mensajes reportados como borrados.
4. Si una entrada falla temporalmente, vuelve a procesarse según el backoff; si el worker se detiene durante el procesamiento, la entrada se recupera después del umbral configurado.
5. Si la sincronización parcial falla, el cursor no queda confirmado en un punto que pueda hacer perder los mensajes pendientes.
6. Un cursor expirado dispara una recuperación acotada por la retención y no genera duplicados.
7. Una entrada que agota sus reintentos aparece en el estado de la cuenta con un error resumido; una cuenta con error no impide procesar las demás.
8. La consulta de estado devuelve datos únicamente al propietario de la cuenta y distingue los pendientes, en procesamiento y terminalmente fallidos.
9. Los casos de desconexión y eliminación de cuenta no dejan entradas que puedan reactivar su recolección.

## Supuestos y decisiones pendientes

- La selección actual de correos (bandeja, categorías, remitentes prioritarios y suscripciones) y la ventana de retención siguen siendo la fuente de criterios para la carga inicial.
- La política exacta para reintentar errores terminales y la retención de esos registros se definirá durante el diseño técnico, manteniendo una vía segura de recuperación.
- La señal de “al día” se basa en trabajo durablemente encolado y en ausencia de pendientes vencidos; no implica que Gmail no haya recibido un mensaje inmediatamente después del último sondeo.
