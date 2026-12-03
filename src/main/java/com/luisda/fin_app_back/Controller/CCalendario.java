package com.luisda.fin_app_back.Controller;

import com.luisda.fin_app_back.DTO.CalendarioConexionDTO;
import com.luisda.fin_app_back.DTO.CalendarioDTO;
import com.luisda.fin_app_back.DTO.DisponibilidadCalendarioDTO;
import com.luisda.fin_app_back.DTO.EventoCalendarioDTO;
import com.luisda.fin_app_back.DTO.PeriodoOcupadoDTO;
import com.luisda.fin_app_back.DTO.SolicitudEventoCalendarioDTO;
import com.luisda.fin_app_back.Model.MFuente;
import com.luisda.fin_app_back.Repository.IFuentes;
import com.luisda.fin_app_back.Services.SCalendario;
import com.luisda.fin_app_back.Services.SUsuarioActivo;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * Endpoints de integración con Google Calendar.
 * Permite conectar una cuenta de Google, listar calendarios y gestionar eventos.
 * Toda operación está asociada al usuario autenticado y aislada por cuenta de Google.
 */
@RestController
@Tag(name = "Google Calendar", description = "Conexión y gestión de eventos de Google Calendar.")
@RequestMapping("/api/calendar")
public class CCalendario {
    private final IFuentes fuentes;
    private final SCalendario calendario;
    private final SUsuarioActivo usuarioActivo;
    @Value("${finapp.cors.allowed-origins:http://localhost:5173}")
    private String origenesPermitidos;

    public CCalendario(IFuentes fuentes, SCalendario calendario, SUsuarioActivo usuarioActivo) {
        this.fuentes = fuentes;
        this.calendario = calendario;
        this.usuarioActivo = usuarioActivo;
    }

    /** Devuelve la URL de autorización de Google OAuth para conectar Google Calendar. */
    @GetMapping("/autorizacion")
    @Operation(summary = "URL de autorización de Google Calendar",
            description = "Genera la URL de consentimiento de Google con los alcances de calendario.")
    public ResponseEntity<?> obtenerUrlAutorizacion(HttpServletRequest request) {
        var usuario = usuarioActivo.obtenerUsuario(request).orElse(null);
        if (usuario == null) return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                .body(Map.of("message", "Inicia sesión en FinApp antes de conectar Google Calendar."));
        String estado = UUID.randomUUID().toString();
        request.getSession().setAttribute("oauth_state_calendar_" + usuario.getIdUsuario(), estado);
        String redirectUri = request.getRequestURL().toString();
        redirectUri = redirectUri.substring(0, redirectUri.length() - "/autorizacion".length()) + "/callback";
        try {
            String url = calendario.urlAutorizacion(redirectUri, estado);
            Map<String, Object> respuesta = new LinkedHashMap<>();
            respuesta.put("url", url);
            respuesta.put("state", estado);
            return ResponseEntity.ok(respuesta);
        } catch (Exception error) {
            return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                    .body(Map.of("message", "No se pudo generar la URL de autorización de Google Calendar."));
        }
    }

    /** Callback de Google OAuth: canjea el código por tokens y conecta la cuenta. */
    @PostMapping("/callback")
    @Operation(summary = "Callback de autorización de Google Calendar",
            description = "Canjea el código de autorización por tokens y vincula la cuenta de Google Calendar al usuario.")
    public ResponseEntity<?> callback(
            @RequestBody SolicitudCodigo solicitud,
            @RequestHeader(value = HttpHeaders.ORIGIN, required = false) String origen,
            @RequestHeader(value = "X-Requested-With", required = false) String cabeceraSolicitud,
            HttpServletRequest request
    ) {
        var usuario = usuarioActivo.obtenerUsuario(request).orElse(null);
        if (usuario == null) return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                .body(Map.of("message", "Inicia sesión en FinApp antes de conectar Google Calendar."));
        if (origen == null || java.util.Arrays.stream(origenesPermitidos.split(","))
                .map(String::trim).noneMatch(origen::equals)) {
            return ResponseEntity.status(HttpStatus.FORBIDDEN)
                    .body(Map.of("message", "Origen no autorizado para conectar Google Calendar."));
        }
        if (!"XmlHttpRequest".equals(cabeceraSolicitud)) {
            return ResponseEntity.status(HttpStatus.FORBIDDEN)
                    .body(Map.of("message", "No se pudo validar la solicitud de autorización."));
        }
        if (solicitud == null || solicitud.code() == null || solicitud.code().isBlank()) {
            return ResponseEntity.badRequest()
                    .body(Map.of("message", "Falta el código de autorización de Google."));
        }
        String estadoSesion = (String) request.getSession()
                .getAttribute("oauth_state_calendar_" + usuario.getIdUsuario());
        if (estadoSesion == null || !estadoSesion.equals(solicitud.state())) {
            return ResponseEntity.status(HttpStatus.FORBIDDEN)
                    .body(Map.of("message", "El parámetro state no coincide. Vuelve a iniciar la conexión."));
        }
        request.getSession().removeAttribute("oauth_state_calendar_" + usuario.getIdUsuario());

        SCalendario.DatosCanje datos;
        try {
            datos = calendario.canjearCodigoParaDatos(solicitud.code(), origen);
        } catch (Exception error) {
            return ResponseEntity.status(HttpStatus.BAD_GATEWAY)
                    .body(Map.of("message", "Google rechazó el canje del código de autorización."));
        }
        String correoGoogle = datos.correo();

        MFuente fuente;
        if (solicitud.expectedAccountId() != null && !solicitud.expectedAccountId().isBlank()) {
            fuente = calendario.buscarFuentePropia(solicitud.expectedAccountId(), usuario.getIdUsuario());
            if (fuente == null) {
                return ResponseEntity.status(HttpStatus.CONFLICT)
                        .body(Map.of("message", "No se encontró la cuenta de Google Calendar registrada."));
            }
        } else {
            List<MFuente> coincidencias = fuentes.findByUsuario_IdUsuarioAndTipoIgnoreCaseAndContenidoIgnoreCase(
                    usuario.getIdUsuario(), "CALENDARIO", correoGoogle);
            fuente = coincidencias.stream().filter(MFuente::tieneConexionCalendar).findFirst()
                    .orElseGet(() -> coincidencias.stream().findFirst()
                            .orElseGet(() -> {
                                MFuente nueva = new MFuente(UUID.randomUUID().toString(), "CALENDARIO", correoGoogle, true,
                                        java.time.LocalDate.now());
                                nueva.setUsuario(usuario);
                                return nueva;
                            }));
        }

        try {
            fuente = calendario.guardarDatosCanje(fuente, datos);
            Map<String, Object> respuesta = new LinkedHashMap<>();
            respuesta.put("email", fuente.getContenido());
            respuesta.put("account_id", fuente.getIdFuente());
            respuesta.put("expires_at", fuente.getExpiraEn().toString());
            return ResponseEntity.ok(respuesta);
        } catch (Exception error) {
            return ResponseEntity.status(HttpStatus.BAD_GATEWAY)
                    .body(Map.of("message", "No se pudo completar la conexión con Google Calendar."));
        }
    }

    /** Lista las cuentas de Google Calendar conectadas del usuario. */
    @GetMapping("/cuentas")
    @Operation(summary = "Listar cuentas de Google Calendar",
            description = "Devuelve las cuentas de Google Calendar vinculadas al usuario autenticado.")
    public ResponseEntity<?> listarCuentas(HttpServletRequest request) {
        var usuario = usuarioActivo.obtenerUsuario(request).orElse(null);
        if (usuario == null) return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                .body(Map.of("message", "No hay una sesión activa."));
        List<CalendarioConexionDTO> resultado = fuentes.findByUsuario_IdUsuario(usuario.getIdUsuario()).stream()
                .filter(f -> "CALENDARIO".equalsIgnoreCase(f.getTipo()) && f.tieneConexionCalendar())
                .map(f -> new CalendarioConexionDTO(f.getIdFuente(), f.getContenido(),
                        f.getExpiraEn() == null ? "" : f.getExpiraEn().toString()))
                .toList();
        return ResponseEntity.ok(resultado);
    }

    /** Devuelve el estado de conexión de una cuenta de Google Calendar del usuario. */
    @GetMapping("/cuentas/{cuentaId}/estado")
    @Operation(summary = "Estado de conexión de Google Calendar",
            description = "Indica si la cuenta de Google Calendar está conectada y cuándo expira el token.")
    public ResponseEntity<?> estadoCuenta(@PathVariable String cuentaId, HttpServletRequest request) {
        var usuario = usuarioActivo.obtenerUsuario(request).orElse(null);
        if (usuario == null) return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                .body(Map.of("message", "No hay una sesión activa."));
        MFuente fuente = calendario.buscarFuentePropia(cuentaId, usuario.getIdUsuario());
        if (fuente == null) return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(Map.of("message", "No se encontró esa cuenta de Google Calendar."));
        return ResponseEntity.ok(Map.of(
                "cuenta_id", fuente.getIdFuente(),
                "email", fuente.getContenido(),
                "conectado", fuente.tieneConexionCalendar(),
                "expires_at", fuente.getExpiraEn() == null ? "" : fuente.getExpiraEn().toString()
        ));
    }

    /** Desconecta una cuenta de Google Calendar del usuario. */
    @DeleteMapping("/cuentas/{cuentaId}")
    @Operation(summary = "Desconectar cuenta de Google Calendar",
            description = "Elimina los tokens almacenados y marca la cuenta como desconectada.")
    public ResponseEntity<?> desconectarCuenta(@PathVariable String cuentaId, HttpServletRequest request) {
        var usuario = usuarioActivo.obtenerUsuario(request).orElse(null);
        if (usuario == null) return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                .body(Map.of("message", "No hay una sesión activa."));
        MFuente fuente = calendario.buscarFuentePropia(cuentaId, usuario.getIdUsuario());
        if (fuente == null) return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(Map.of("message", "No se encontró esa cuenta de Google Calendar."));
        calendario.desconectar(fuente);
        return ResponseEntity.noContent().build();
    }

    /** Desconecta todas las cuentas de Google Calendar del usuario. */
    @DeleteMapping("/conexion")
    @Operation(summary = "Desconectar todas las cuentas de Google Calendar",
            description = "Elimina los tokens de todas las cuentas de Google Calendar del usuario.")
    public ResponseEntity<?> desconectarTodas(HttpServletRequest request) {
        var usuario = usuarioActivo.obtenerUsuario(request).orElse(null);
        if (usuario == null) return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                .body(Map.of("message", "No hay una sesión activa."));
        List<MFuente> cuentas = fuentes.findByUsuario_IdUsuario(usuario.getIdUsuario()).stream()
                .filter(f -> "CALENDARIO".equalsIgnoreCase(f.getTipo())).toList();
        cuentas.forEach(calendario::desconectar);
        fuentes.saveAll(cuentas);
        return ResponseEntity.noContent().build();
    }

    /** Lista los calendarios accesibles de la cuenta de Google Calendar conectada. */
    @GetMapping("/calendarios")
    @Operation(summary = "Listar calendarios de Google",
            description = "Devuelve los calendarios accesibles de la cuenta de Google Calendar conectada.")
    public ResponseEntity<?> listarCalendarios(
            @RequestParam(name = "cuentaId", required = false) String cuentaId,
            HttpServletRequest request) {
        var usuario = usuarioActivo.obtenerUsuario(request).orElse(null);
        if (usuario == null) return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                .body(Map.of("message", "No hay una sesión activa."));
        MFuente fuente = resolverCuenta(cuentaId, usuario.getIdUsuario());
        if (fuente == null) return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(Map.of("message", "No se encontró una cuenta de Google Calendar conectada."));
        try {
            List<CalendarioDTO> calendarios = calendario.listarCalendarios(fuente);
            return ResponseEntity.ok(calendarios);
        } catch (SCalendario.CuentaCalendarRequiereReconectarException error) {
            return ResponseEntity.status(HttpStatus.CONFLICT)
                    .body(Map.of("requires_reconnect", true,
                            "message", "La autorización de Google Calendar venció. Conecta la cuenta de nuevo."));
        } catch (Exception error) {
            return ResponseEntity.status(HttpStatus.BAD_GATEWAY)
                    .body(Map.of("message", "No se pudieron consultar los calendarios de Google."));
        }
    }

    /** Consulta eventos de un calendario dentro de un rango de fechas. */
    @GetMapping("/calendarios/{calendarId}/eventos")
    @Operation(summary = "Consultar eventos de Google Calendar",
            description = "Devuelve los eventos de un calendario en el rango de fechas indicado.")
    public ResponseEntity<?> consultarEventos(
            @PathVariable String calendarId,
            @RequestParam(name = "cuentaId", required = false) String cuentaId,
            @RequestParam(name = "desde") Instant desde,
            @RequestParam(name = "hasta") Instant hasta,
            @RequestParam(name = "pageToken", required = false) String pageToken,
            HttpServletRequest request) {
        var usuario = usuarioActivo.obtenerUsuario(request).orElse(null);
        if (usuario == null) return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                .body(Map.of("message", "No hay una sesión activa."));
        MFuente fuente = resolverCuenta(cuentaId, usuario.getIdUsuario());
        if (fuente == null) return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(Map.of("message", "No se encontró una cuenta de Google Calendar conectada."));
        if (desde == null || hasta == null || !hasta.isAfter(desde)) {
            return ResponseEntity.badRequest()
                    .body(Map.of("message", "El rango de fechas no es válido."));
        }
        try {
            List<EventoCalendarioDTO> eventos = calendario.consultarEventos(fuente, calendarId, desde, hasta, pageToken);
            Map<String, Object> respuesta = new LinkedHashMap<>();
            respuesta.put("eventos", eventos);
            respuesta.put("calendar_id", calendarId);
            return ResponseEntity.ok(respuesta);
        } catch (SCalendario.CuentaCalendarRequiereReconectarException error) {
            return ResponseEntity.status(HttpStatus.CONFLICT)
                    .body(Map.of("requires_reconnect", true,
                            "message", "La autorización de Google Calendar venció. Conecta la cuenta de nuevo."));
        } catch (Exception error) {
            return ResponseEntity.status(HttpStatus.BAD_GATEWAY)
                    .body(Map.of("message", "No se pudieron consultar los eventos de Google Calendar."));
        }
    }

    /** Crea un evento en un calendario de Google. */
    @PostMapping("/calendarios/{calendarId}/eventos")
    @Operation(summary = "Crear evento de Google Calendar",
            description = "Crea un nuevo evento en un calendario de la cuenta conectada.")
    public ResponseEntity<?> crearEvento(
            @PathVariable String calendarId,
            @RequestParam(name = "cuentaId", required = false) String cuentaId,
            @RequestBody SolicitudEventoCalendarioDTO solicitud,
            HttpServletRequest request) {
        var usuario = usuarioActivo.obtenerUsuario(request).orElse(null);
        if (usuario == null) return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                .body(Map.of("message", "No hay una sesión activa."));
        MFuente fuente = resolverCuenta(cuentaId, usuario.getIdUsuario());
        if (fuente == null) return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(Map.of("message", "No se encontró una cuenta de Google Calendar conectada."));
        if (solicitud == null || solicitud.calendarioId() == null
                || !solicitud.calendarioId().equals(calendarId)) {
            return ResponseEntity.badRequest()
                    .body(Map.of("message", "El identificador del calendario no coincide."));
        }
        if (solicitud.titulo() == null || solicitud.titulo().isBlank()
                || solicitud.inicio() == null || solicitud.fin() == null
                || !solicitud.fin().isAfter(solicitud.inicio())) {
            return ResponseEntity.badRequest()
                    .body(Map.of("message", "Los datos del evento no son válidos."));
        }
        try {
            EventoCalendarioDTO creado = calendario.crearEvento(fuente, calendarId, solicitud);
            return ResponseEntity.status(HttpStatus.CREATED).body(creado);
        } catch (SCalendario.CuentaCalendarRequiereReconectarException error) {
            return ResponseEntity.status(HttpStatus.CONFLICT)
                    .body(Map.of("requires_reconnect", true,
                            "message", "La autorización de Google Calendar venció. Conecta la cuenta de nuevo."));
        } catch (Exception error) {
            return ResponseEntity.status(HttpStatus.BAD_GATEWAY)
                    .body(Map.of("message", "No se pudo crear el evento en Google Calendar."));
        }
    }

    /** Actualiza un evento existente de Google Calendar. */
    @PutMapping("/calendarios/{calendarId}/eventos/{eventoId}")
    @Operation(summary = "Actualizar evento de Google Calendar",
            description = "Actualiza un evento existente en un calendario de la cuenta conectada.")
    public ResponseEntity<?> actualizarEvento(
            @PathVariable String calendarId,
            @PathVariable String eventoId,
            @RequestParam(name = "cuentaId", required = false) String cuentaId,
            @RequestBody SolicitudEventoCalendarioDTO solicitud,
            HttpServletRequest request) {
        var usuario = usuarioActivo.obtenerUsuario(request).orElse(null);
        if (usuario == null) return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                .body(Map.of("message", "No hay una sesión activa."));
        MFuente fuente = resolverCuenta(cuentaId, usuario.getIdUsuario());
        if (fuente == null) return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(Map.of("message", "No se encontró una cuenta de Google Calendar conectada."));
        if (solicitud == null || solicitud.calendarioId() == null
                || !solicitud.calendarioId().equals(calendarId)) {
            return ResponseEntity.badRequest()
                    .body(Map.of("message", "El identificador del calendario no coincide."));
        }
        try {
            EventoCalendarioDTO actualizado = calendario.actualizarEvento(fuente, calendarId, eventoId, solicitud);
            return ResponseEntity.ok(actualizado);
        } catch (SCalendario.CuentaCalendarRequiereReconectarException error) {
            return ResponseEntity.status(HttpStatus.CONFLICT)
                    .body(Map.of("requires_reconnect", true,
                            "message", "La autorización de Google Calendar venció. Conecta la cuenta de nuevo."));
        } catch (Exception error) {
            return ResponseEntity.status(HttpStatus.BAD_GATEWAY)
                    .body(Map.of("message", "No se pudo actualizar el evento en Google Calendar."));
        }
    }

    /** Elimina un evento de Google Calendar. */
    @DeleteMapping("/calendarios/{calendarId}/eventos/{eventoId}")
    @Operation(summary = "Eliminar evento de Google Calendar",
            description = "Elimina un evento de un calendario de la cuenta conectada.")
    public ResponseEntity<?> eliminarEvento(
            @PathVariable String calendarId,
            @PathVariable String eventoId,
            @RequestParam(name = "cuentaId", required = false) String cuentaId,
            HttpServletRequest request) {
        var usuario = usuarioActivo.obtenerUsuario(request).orElse(null);
        if (usuario == null) return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                .body(Map.of("message", "No hay una sesión activa."));
        MFuente fuente = resolverCuenta(cuentaId, usuario.getIdUsuario());
        if (fuente == null) return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(Map.of("message", "No se encontró una cuenta de Google Calendar conectada."));
        try {
            calendario.eliminarEvento(fuente, calendarId, eventoId);
            return ResponseEntity.noContent().build();
        } catch (SCalendario.CuentaCalendarRequiereReconectarException error) {
            return ResponseEntity.status(HttpStatus.CONFLICT)
                    .body(Map.of("requires_reconnect", true,
                            "message", "La autorización de Google Calendar venció. Conecta la cuenta de nuevo."));
        } catch (Exception error) {
            return ResponseEntity.status(HttpStatus.BAD_GATEWAY)
                    .body(Map.of("message", "No se pudo eliminar el evento de Google Calendar."));
        }
    }

    /** Consulta la disponibilidad (free/busy) de uno o varios calendarios. */
    @PostMapping("/disponibilidad")
    @Operation(summary = "Consultar disponibilidad de calendarios",
            description = "Devuelve los períodos ocupados de los calendarios solicitados en el intervalo indicado.")
    public ResponseEntity<?> consultarDisponibilidad(
            @RequestParam(name = "cuentaId", required = false) String cuentaId,
            @RequestBody(required = false) SolicitudDisponibilidad solicitud,
            HttpServletRequest request) {
        var usuario = usuarioActivo.obtenerUsuario(request).orElse(null);
        if (usuario == null) return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                .body(Map.of("message", "No hay una sesión activa."));
        MFuente fuente = resolverCuenta(cuentaId, usuario.getIdUsuario());
        if (fuente == null) return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(Map.of("message", "No se encontró una cuenta de Google Calendar conectada."));
        if (solicitud == null || solicitud.calendariosIds() == null || solicitud.calendariosIds().isEmpty()
                || solicitud.desde() == null || solicitud.hasta() == null
                || !solicitud.hasta().isAfter(solicitud.desde())) {
            return ResponseEntity.badRequest()
                    .body(Map.of("message", "La solicitud de disponibilidad no es válida."));
        }
        try {
            List<DisponibilidadCalendarioDTO> resultado = calendario.consultarDisponibilidad(
                    fuente, solicitud.calendariosIds(), solicitud.desde(), solicitud.hasta());
            return ResponseEntity.ok(resultado);
        } catch (SCalendario.CuentaCalendarRequiereReconectarException error) {
            return ResponseEntity.status(HttpStatus.CONFLICT)
                    .body(Map.of("requires_reconnect", true,
                            "message", "La autorización de Google Calendar venció. Conecta la cuenta de nuevo."));
        } catch (Exception error) {
            return ResponseEntity.status(HttpStatus.BAD_GATEWAY)
                    .body(Map.of("message", "No se pudo consultar la disponibilidad de Google Calendar."));
        }
    }

    private MFuente resolverCuenta(String cuentaId, String idUsuario) {
        if (cuentaId == null || cuentaId.isBlank()) {
            return calendario.buscarFuenteConectada(idUsuario);
        }
        return calendario.buscarFuentePropia(cuentaId, idUsuario);
    }

    public record SolicitudCodigo(
            String code,
            @com.fasterxml.jackson.annotation.JsonProperty("expected_account_id") String expectedAccountId,
            @com.fasterxml.jackson.annotation.JsonProperty("state") String state
    ) { }

    public record SolicitudDisponibilidad(
            List<String> calendariosIds,
            Instant desde,
            Instant hasta
    ) { }
}
