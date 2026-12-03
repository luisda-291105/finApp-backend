# 066 — Administrador de contraseñas y claves

## Estado

Propuesta.

## Contexto

FinApp ya permite guardar información financiera y referencias de tarjetas, pero no dispone de un lugar para conservar las credenciales de acceso a servicios, equipos y recursos del usuario. Hoy esas contraseñas y claves quedan dispersas en notas, navegadores o archivos sin una protección uniforme.

Se requiere una nueva sección, el administrador de contraseñas, donde el usuario pueda registrar y consultar credenciales de forma segura. Cada credencial se identifica por una imagen y por un nombre, un DNS o una IP, y contiene el usuario y la contraseña o clave de acceso. La contraseña solo debe mostrarse cuando el usuario lo solicite de forma explícita y nunca debe viajar en los listados ni quedar expuesta en registros.

## Objetivo

Incorporar una bóveda personal de contraseñas y claves, aislada por usuario y cifrada en reposo, que permita crear, listar, buscar, editar, consultar y eliminar credenciales sin exponer los secretos de forma accidental.

## Alcance

- Alta de credenciales con imagen, identificador del recurso (nombre, DNS o IP), usuario y contraseña.
- Listado y búsqueda de credenciales propias sin revelar la contraseña.
- Consulta explícita de la contraseña de una credencial propia.
- Edición y eliminación de credenciales propias.
- Cifrado de la contraseña en reposo y separación estricta de los datos por usuario.
- Validación y almacenamiento de la imagen asociada.

Fuera de alcance: compartir credenciales entre usuarios o grupos, autocompletado en navegador, extensión de navegador, generación automática de contraseñas, importación desde otros gestores y sincronización entre dispositivos más allá de la cuenta existente.

## Requisitos funcionales

### RF-01. Registro de credencial

El sistema debe permitir crear una credencial con los siguientes datos:

- **Imagen**: referencia visual del servicio o recurso. Puede ser opcional.
- **Identificador del recurso**: nombre, DNS o IP. Es obligatorio.
- **Usuario**: nombre de usuario o cuenta de acceso. Puede ser opcional.
- **Contraseña o clave**: secreto de acceso. Puede ser opcional.

Cada credencial debe pertenecer a un único usuario y recibir un identificador interno propio.

### RF-02. Validación de datos

El identificador del recurso debe aceptar indistintamente un nombre, un nombre de dominio (DNS) o una dirección IP. El sistema debe rechazar valores vacíos o demasiado largos y conservar el texto tal como lo escribió el usuario, sin normalizarlo de forma que altere su significado.

La imagen debe validarse por tipo y tamaño permitidos. Si la imagen no es válida, la credencial no debe crearse ni actualizarse parcialmente.

### RF-03. Listado y búsqueda

El listado de credenciales debe devolver únicamente las del usuario autenticado y nunca debe incluir la contraseña ni material cifrado. Cada elemento debe mostrar como mínimo su identificador interno, imagen, identificador del recurso, usuario y fechas de creación y actualización.

El sistema debe permitir buscar entre las credenciales propias por identificador del recurso o por usuario de acceso, sin distinguir mayúsculas y minúsculas cuando el tipo de dato lo permita. La búsqueda no debe revelar credenciales de otros usuarios.

### RF-04. Consulta explícita de la contraseña

La contraseña solo debe devolverse mediante una operación explícita sobre una credencial propia, distinta del listado y del detalle general. El sistema debe verificar la propiedad de la credencial antes de descifrarla.

La respuesta con la contraseña no debe almacenarse en caché ni incluirse en registros operativos. Si el secreto no puede descifrarse, el sistema debe devolver un error controlado sin exponer detalles internos.

### RF-05. Edición

El usuario debe poder actualizar la imagen, el identificador del recurso, el usuario y la contraseña de una credencial propia. Si la contraseña no se envía en la actualización, debe conservarse la existente; si se envía vacía de forma explícita, la operación debe rechazarse.

La edición debe validar los mismos campos que el alta y no debe permitir modificar la propiedad de la credencial.

### RF-06. Eliminación

El usuario debe poder eliminar una credencial propia. Una credencial eliminada no debe aparecer en listados ni búsquedas y su secreto no debe seguir siendo recuperable. La eliminación de una credencial ajena o inexistente debe responder como no encontrada.

### RF-07. Cifrado y manejo del secreto

La contraseña o clave debe almacenarse cifrada en reposo con un algoritmo autenticado y una clave disponible solo en el entorno del backend. Nunca debe guardarse en texto plano, ni enviarse al cliente fuera de la consulta explícita de la contraseña.

El identificador del recurso, el usuario de acceso y la imagen no se consideran secretos, pero tampoco deben exponerse a otros usuarios. Los registros, mensajes de error y trazas no deben contener contraseñas, material cifrado ni cuerpos completos de las solicitudes.

### RF-08. Aislamiento por usuario

Toda operación debe estar asociada al usuario autenticado. Ningún endpoint debe permitir leer, buscar, actualizar, revelar o eliminar credenciales de otra cuenta, aunque se conozca el identificador interno.

Las respuestas de recursos ajenos deben ser indistinguibles de las de recursos inexistentes.

### RF-09. Imagen asociada

La imagen debe almacenarse de forma que pueda recuperarse junto con la credencial y debe poder reemplazarse o retirarse en una edición. El sistema debe definir un tamaño máximo y formatos permitidos, y debe servir la imagen sin exigir la exposición del secreto.

Si la imagen no está disponible, el listado y la consulta de la credencial deben seguir funcionando y mostrar un valor por defecto definido por el cliente.

### RF-10. Ciclo de vida de la cuenta

Al eliminar una cuenta de usuario, sus credenciales y sus imágenes asociadas deben retirarse conforme a las reglas de ciclo de vida vigentes. Las credenciales no deben quedar accesibles para ningún usuario después de la eliminación de la cuenta propietaria.

## Requisitos no funcionales

- Cifrar cada contraseña de forma individual, con nonce aleatorio y verificación de integridad, reutilizando el mecanismo de cifrado del backend cuando sea compatible o uno equivalente con secreto dedicado.
- No derivar la clave de cifrado del secreto de sesión ni de datos que el usuario pueda controlar.
- Limitar el tamaño de las imágenes y de los campos de texto para evitar abusos de almacenamiento.
- Aplicar autorización por propietario en todas las operaciones, incluidas las de imagen y revelado.
- Evitar respuestas diferenciales que permitan enumerar credenciales de otros usuarios.
- Mantener la operación segura ante reintentos del cliente: crear dos veces la misma solicitud no debe generar duplicados accidentales cuando el cliente reenvíe el mismo identificador de operación, si se adopta esa garantía.
- Conservar trazabilidad suficiente para diagnóstico sin registrar secretos.

## Criterios de aceptación

1. Un usuario autenticado puede crear una credencial con imagen, identificador del recurso, usuario y contraseña, y la credencial queda asociada únicamente a su cuenta.
2. El listado devuelve solo las credenciales del usuario autenticado y no contiene la contraseña ni material cifrado.
3. La búsqueda por nombre, DNS o IP y por usuario de acceso encuentra las credenciales propias y nunca las de otro usuario.
4. La consulta explícita de la contraseña devuelve el valor correcto al propietario y responde como no encontrada para cualquier otro usuario.
5. La contraseña queda almacenada cifrada en la base de datos y no aparece en registros ni en respuestas de listado o detalle.
6. Una edición sin nueva contraseña conserva la anterior; una edición con contraseña vacía se rechaza.
7. Una credencial eliminada deja de aparecer en listados y búsquedas y su secreto deja de ser recuperable.
8. Una imagen inválida o demasiado grande impide la creación o actualización y devuelve un error controlado.
9. Al eliminar la cuenta propietaria, sus credenciales e imágenes asociadas dejan de ser accesibles.
10. Un identificador de credencial ajeno responde igual que uno inexistente, sin filtrar su existencia.

## Supuestos y decisiones pendientes

- El administrador de contraseñas es personal: no contempla compartir credenciales entre usuarios, grupos ni fuentes.
- La imagen puede ser opcional y puede implementarse como archivo almacenado o referencia validada; la decisión exacta se tomará en el diseño técnico.
- No se incluye generación automática de contraseñas ni evaluación de fortaleza en esta versión, salvo que el diseño lo requiera como mejora posterior.
- La política exacta de formatos y tamaño máximo de imagen, así como la posibilidad de asociar notas opcionales, se definirá durante el diseño técnico.
- La protección del secreto en tránsito depende de que el cliente use HTTPS; el backend no debe exponer la contraseña por canales no seguros.
