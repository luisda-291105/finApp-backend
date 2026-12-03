package com.luisda.fin_app_back.Services;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.luisda.fin_app_back.DTO.CalendarioDTO;
import com.luisda.fin_app_back.DTO.DisponibilidadCalendarioDTO;
import com.luisda.fin_app_back.DTO.EventoCalendarioDTO;
import com.luisda.fin_app_back.DTO.PeriodoOcupadoDTO;
import com.luisda.fin_app_back.DTO.SolicitudEventoCalendarioDTO;
import com.luisda.fin_app_back.Model.MFuente;
import com.luisda.fin_app_back.Repository.IFuentes;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.util.UriComponentsBuilder;

import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import java.io.IOException;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Base64;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * @uso               Gestiona la conexión y llamadas a Google Calendar de un usuario
 * @capa              Servicio
 * @responsabilidades Canjear y renovar tokens OAuth, cifrarlos en reposo, y llamar a la API
 *                    de Google Calendar (calendarios, eventos y disponibilidad)
 * @datos             Tokens de acceso y actualización cifrados, eventos y calendarios de Google
 * @dependencias      IFuentes, SGmailMensajes (cifrado y credenciales OAuth)
 * @usadoPor          CCalendario
 */
@Service
public class SCalendario {

    private static final String URL_TOKEN_GOOGLE = "https://oauth2.googleapis.com/token";
    private static final String URL_CALENDARIOS = "https://www.googleapis.com/calendar/v3/users/me/calendarList";
    private static final String URL_EVENTOS = "https://www.googleapis.com/calendar/v3/calendars/%s/events";
    private static final String URL_DISPONIBILIDAD = "https://www.googleapis.com/calendar/v3/freeBusy";
    private static final int DURACION_TOKEN_SEGUNDOS_POR_DEFECTO = 3600;
    private static final int MARGEN_RENOVACION_SEGUNDOS = 60;
    private static final int TAMANO_PAGINA_EVENTOS = 250;

    private volatile RestClient clienteHttp;
    private final ObjectMapper objectMapper = new ObjectMapper();
    private final IFuentes fuentes;
    private final SGmailMensajes servicioGmail;
    private final SecureRandom random = new SecureRandom();

    @Value("${finapp.google.client-id:${GOOGLE_CLIENT_ID:}}") private String clientId;
    @Value("${finapp.google.client-secret:${GOOGLE_CLIENT_SECRET:}}") private String clientSecret;
    @Value("${finapp.google.credentials-file:${GOOGLE_OAUTH_CREDENTIALS_FILE:client_secret_2_1064872593009-3arpd7098fqkrutcp5ut8pr2i7225jbk.apps.googleusercontent.com.json}}")
    private String archivoCredenciales;

    public SCalendario(IFuentes fuentes, SGmailMensajes servicioGmail) {
        this.fuentes = fuentes;
        this.servicioGmail = servicioGmail;
    }

    private RestClient clienteHttp() {
        RestClient cliente = clienteHttp;
        if (cliente != null) return cliente;
        synchronized (this) {
            if (clienteHttp == null) clienteHttp = RestClient.create();
            return clienteHttp;
        }
    }

    private <T> T respuestaJson(RestClient.RequestHeadersSpec<?> solicitud, Class<T> tipo) {
        String contenido = solicitud.retrieve().body(String.class);
        if (contenido == null || contenido.isBlank()) return null;
        try {
            return objectMapper.readValue(contenido, tipo);
        } catch (IOException error) {
            throw new RestClientException("Google devolvió una respuesta JSON no válida.", error);
        }
    }

    /** Genera la URL de autorización de Google OAuth para Google Calendar. */
    public String urlAutorizacion(String redirectUri, String state) throws IOException {
        return UriComponentsBuilder.fromUriString("https://accounts.google.com/o/oauth2/v2/auth")
                .queryParam("client_id", credenciales().clientId())
                .queryParam("redirect_uri", redirectUri)
                .queryParam("response_type", "code")
                .queryParam("scope", "https://www.googleapis.com/auth/calendar https://www.googleapis.com/auth/calendar.events")
                .queryParam("access_type", "offline")
                .queryParam("prompt", "consent")
                .queryParam("state", state)
                .build().encode().toUriString();
    }

    /** Datos del canje de código de Google, antes de persistir. */
    public record DatosCanje(String accessToken, String refreshToken, Long expiresIn, String scope, String correo) { }

    /** Canjea el código de autorización por tokens y devuelve los datos sin persistir. */
    public DatosCanje canjearCodigoParaDatos(String codigo, String redirectUri)
            throws IOException, GeneralSecurityException {
        var credenciales = credenciales();
        var formulario = new java.util.LinkedHashMap<String, String>();
        formulario.put("code", codigo);
        formulario.put("client_id", credenciales.clientId());
        formulario.put("client_secret", credenciales.clientSecret());
        formulario.put("redirect_uri", redirectUri);
        formulario.put("grant_type", "authorization_code");

        GoogleOAuthTokenDTO respuesta = respuestaJson(clienteHttp().post().uri(URL_TOKEN_GOOGLE)
                .contentType(org.springframework.http.MediaType.APPLICATION_FORM_URLENCODED)
                .body(formulario), GoogleOAuthTokenDTO.class);
        if (respuesta == null || respuesta.accessToken() == null || respuesta.accessToken().isBlank()) {
            throw new IllegalStateException("Google no devolvió un token de acceso.");
        }
        String accessToken = respuesta.accessToken().trim();
        String correo = obtenerCorreoGoogle(accessToken);
        String refreshToken = respuesta.refreshToken() == null ? "" : respuesta.refreshToken().trim();
        return new DatosCanje(accessToken, refreshToken,
                respuesta.expiresIn() == null ? DURACION_TOKEN_SEGUNDOS_POR_DEFECTO : respuesta.expiresIn(),
                respuesta.scope(), correo);
    }

    /** Guarda los datos del canje en la fuente del usuario y la persiste. */
    public MFuente guardarDatosCanje(MFuente fuente, DatosCanje datos)
            throws IOException, GeneralSecurityException {
        var credenciales = credenciales();
        fuente.setTipo("CALENDARIO");
        fuente.setContenido(datos.correo());
        fuente.setEstado(true);
        String refreshToken = datos.refreshToken();
        if (refreshToken.isBlank() && !fuente.tieneConexionCalendar()) {
            throw new IllegalStateException("Google no entregó un refresh token. Vuelve a conectar y acepta el consentimiento de Calendar.");
        }
        if (!refreshToken.isBlank()) fuente.setRefreshTokenCifrado(cifrar(refreshToken, credenciales.clientSecret()));
        fuente.setAccessTokenCifrado(cifrar(datos.accessToken(), credenciales.clientSecret()));
        fuente.setExpiraEn(Instant.now().plusSeconds(datos.expiresIn()));
        fuente.setGmailScopeConcedido(datos.scope());
        return fuentes.save(fuente);
    }

    /** Canjea el código de autorización por tokens y los almacena en la fuente del usuario. */
    public MFuente canjearCodigo(MFuente fuente, String codigo, String redirectUri)
            throws IOException, GeneralSecurityException {
        DatosCanje datos = canjearCodigoParaDatos(codigo, redirectUri);
        return guardarDatosCanje(fuente, datos);
    }

    /** Devuelve o renueva el token de acceso de la fuente Calendar indicada. */
    public String tokenAccesoActual(MFuente fuente) throws IOException, GeneralSecurityException {
        var credenciales = credenciales();
        if (fuente.getExpiraEn() != null && fuente.getExpiraEn().isAfter(Instant.now().plusSeconds(MARGEN_RENOVACION_SEGUNDOS))
                && fuente.getAccessTokenCifrado() != null && !fuente.getAccessTokenCifrado().isBlank()) {
            return descifrar(fuente.getAccessTokenCifrado(), credenciales.clientSecret());
        }
        if (fuente.getRefreshTokenCifrado() == null || fuente.getRefreshTokenCifrado().isBlank()) {
            throw new CuentaCalendarRequiereReconectarException();
        }
        GoogleOAuthTokenDTO renovacion = renovarToken(descifrar(fuente.getRefreshTokenCifrado(), credenciales.clientSecret()), credenciales);
        String token = renovacion == null || renovacion.accessToken() == null ? "" : renovacion.accessToken().trim();
        if (token.isBlank()) throw new CuentaCalendarRequiereReconectarException();
        long duracion = renovacion.expiresIn() == null || renovacion.expiresIn() <= 0
                ? DURACION_TOKEN_SEGUNDOS_POR_DEFECTO : renovacion.expiresIn();
        fuente.setAccessTokenCifrado(cifrar(token, credenciales.clientSecret()));
        fuente.setExpiraEn(Instant.now().plusSeconds(duracion));
        fuentes.save(fuente);
        return token;
    }

    /** Lista los calendarios accesibles de la cuenta conectada. */
    public List<CalendarioDTO> listarCalendarios(MFuente fuente) throws IOException, GeneralSecurityException {
        String token = tokenAccesoActual(fuente);
        List<CalendarioDTO> resultado = new ArrayList<>();
        String pageToken = "";
        do {
            var builder = UriComponentsBuilder.fromUriString(URL_CALENDARIOS)
                    .queryParam("maxResults", TAMANO_PAGINA_EVENTOS);
            if (!pageToken.isBlank()) builder.queryParam("pageToken", pageToken);
            JsonNode pagina = respuestaJson(clienteHttp().get().uri(builder.build().encode().toUri())
                    .headers(h -> h.setBearerAuth(token)), JsonNode.class);
            JsonNode items = pagina == null ? null : pagina.path("items");
            if (items != null && items.isArray()) {
                for (JsonNode item : items) {
                    String id = item.path("id").asText("");
                    if (id.isBlank()) continue;
                    resultado.add(new CalendarioDTO(
                            id,
                            item.path("summary").asText("Calendario sin nombre"),
                            item.path("description").asText(""),
                            item.path("timeZone").asText("UTC"),
                            item.path("primary").asBoolean(false)
                    ));
                }
            }
            pageToken = pagina == null ? "" : pagina.path("nextPageToken").asText("");
        } while (!pageToken.isBlank());
        return resultado;
    }

    /** Consulta eventos de un calendario dentro de un rango de fechas. */
    public List<EventoCalendarioDTO> consultarEventos(MFuente fuente, String calendarioId,
                                                      Instant desde, Instant hasta, String pageTokenIn)
            throws IOException, GeneralSecurityException {
        String token = tokenAccesoActual(fuente);
        List<EventoCalendarioDTO> resultado = new ArrayList<>();
        String pageToken = pageTokenIn;
        do {
            var builder = UriComponentsBuilder.fromUriString(URL_EVENTOS.formatted(calendarioId))
                    .queryParam("timeMin", desde.toString())
                    .queryParam("timeMax", hasta.toString())
                    .queryParam("singleEvents", true)
                    .queryParam("orderBy", "startTime")
                    .queryParam("maxResults", TAMANO_PAGINA_EVENTOS);
            if (pageToken != null && !pageToken.isBlank()) builder.queryParam("pageToken", pageToken);
            JsonNode pagina = respuestaJson(clienteHttp().get().uri(builder.build().encode().toUri())
                    .headers(h -> h.setBearerAuth(token)), JsonNode.class);
            JsonNode items = pagina == null ? null : pagina.path("items");
            if (items != null && items.isArray()) {
                for (JsonNode item : items) {
                    String id = item.path("id").asText("");
                    if (id.isBlank()) continue;
                    JsonNode inicio = item.path("start");
                    JsonNode fin = item.path("end");
                    Instant instanteInicio = parsearInstante(inicio);
                    Instant instanteFin = parsearInstante(fin);
                    resultado.add(new EventoCalendarioDTO(
                            id,
                            calendarioId,
                            item.path("summary").asText("Sin título"),
                            item.path("description").asText(""),
                            instanteInicio,
                            instanteFin,
                            inicio.path("timeZone").asText("UTC"),
                            item.path("status").asText("confirmado"),
                            item.path("creator").path("email").asText(""),
                            item.path("organizer").path("email").asText(""),
                            item.path("htmlLink").asText("")
                    ));
                }
            }
            pageToken = pagina == null ? "" : pagina.path("nextPageToken").asText("");
        } while (pageToken != null && !pageToken.isBlank());
        return resultado;
    }

    /** Crea un evento en un calendario de la cuenta conectada. */
    public EventoCalendarioDTO crearEvento(MFuente fuente, String calendarioId,
                                           SolicitudEventoCalendarioDTO solicitud)
            throws IOException, GeneralSecurityException {
        String token = tokenAccesoActual(fuente);
        Map<String, Object> cuerpo = new java.util.LinkedHashMap<>();
        cuerpo.put("summary", solicitud.titulo());
        cuerpo.put("description", solicitud.descripcion());
        Map<String, String> inicio = new java.util.LinkedHashMap<>();
        inicio.put("dateTime", solicitud.inicio().toString());
        if (solicitud.zonaHoraria() != null && !solicitud.zonaHoraria().isBlank()) {
            inicio.put("timeZone", solicitud.zonaHoraria());
        }
        Map<String, String> fin = new java.util.LinkedHashMap<>();
        fin.put("dateTime", solicitud.fin().toString());
        if (solicitud.zonaHoraria() != null && !solicitud.zonaHoraria().isBlank()) {
            fin.put("timeZone", solicitud.zonaHoraria());
        }
        cuerpo.put("start", inicio);
        cuerpo.put("end", fin);
        JsonNode respuesta = respuestaJson(clienteHttp().post()
                .uri(URL_EVENTOS.formatted(calendarioId))
                .headers(h -> h.setBearerAuth(token))
                .contentType(org.springframework.http.MediaType.APPLICATION_JSON)
                .body(cuerpo), JsonNode.class);
        return mapearEvento(respuesta, calendarioId);
    }

    /** Actualiza un evento existente de un calendario. */
    public EventoCalendarioDTO actualizarEvento(MFuente fuente, String calendarioId, String eventoId,
                                                SolicitudEventoCalendarioDTO solicitud)
            throws IOException, GeneralSecurityException {
        String token = tokenAccesoActual(fuente);
        Map<String, Object> cuerpo = new java.util.LinkedHashMap<>();
        cuerpo.put("summary", solicitud.titulo());
        cuerpo.put("description", solicitud.descripcion());
        Map<String, String> inicio = new java.util.LinkedHashMap<>();
        inicio.put("dateTime", solicitud.inicio().toString());
        if (solicitud.zonaHoraria() != null && !solicitud.zonaHoraria().isBlank()) {
            inicio.put("timeZone", solicitud.zonaHoraria());
        }
        Map<String, String> fin = new java.util.LinkedHashMap<>();
        fin.put("dateTime", solicitud.fin().toString());
        if (solicitud.zonaHoraria() != null && !solicitud.zonaHoraria().isBlank()) {
            fin.put("timeZone", solicitud.zonaHoraria());
        }
        cuerpo.put("start", inicio);
        cuerpo.put("end", fin);
        JsonNode respuesta = respuestaJson(clienteHttp().put()
                .uri(URL_EVENTOS.formatted(calendarioId) + "/" + eventoId)
                .headers(h -> h.setBearerAuth(token))
                .contentType(org.springframework.http.MediaType.APPLICATION_JSON)
                .body(cuerpo), JsonNode.class);
        return mapearEvento(respuesta, calendarioId);
    }

    /** Elimina un evento de un calendario. */
    public void eliminarEvento(MFuente fuente, String calendarioId, String eventoId)
            throws IOException, GeneralSecurityException {
        String token = tokenAccesoActual(fuente);
        clienteHttp().delete()
                .uri(URL_EVENTOS.formatted(calendarioId) + "/" + eventoId)
                .headers(h -> h.setBearerAuth(token))
                .retrieve()
                .toBodilessEntity();
    }

    /** Consulta la disponibilidad (free/busy) de uno o varios calendarios. */
    public List<DisponibilidadCalendarioDTO> consultarDisponibilidad(MFuente fuente,
                                                                     List<String> calendariosIds,
                                                                     Instant desde, Instant hasta)
            throws IOException, GeneralSecurityException {
        String token = tokenAccesoActual(fuente);
        Map<String, Object> cuerpo = new java.util.LinkedHashMap<>();
        cuerpo.put("timeMin", desde.toString());
        cuerpo.put("timeMax", hasta.toString());
        List<Map<String, String>> items = new ArrayList<>();
        for (String id : calendariosIds) {
            Map<String, String> item = new java.util.LinkedHashMap<>();
            item.put("id", id);
            items.add(item);
        }
        cuerpo.put("items", items);
        JsonNode respuesta = respuestaJson(clienteHttp().post()
                .uri(URL_DISPONIBILIDAD)
                .headers(h -> h.setBearerAuth(token))
                .contentType(org.springframework.http.MediaType.APPLICATION_JSON)
                .body(cuerpo), JsonNode.class);
        List<DisponibilidadCalendarioDTO> resultado = new ArrayList<>();
        JsonNode calendarios = respuesta == null ? null : respuesta.path("calendars");
        if (calendarios != null && calendarios.isObject()) {
            calendarios.fields().forEachRemaining(entrada -> {
                String id = entrada.getKey();
                JsonNode valor = entrada.getValue();
                List<PeriodoOcupadoDTO> ocupados = new ArrayList<>();
                JsonNode bloques = valor.path("busy");
                if (bloques != null && bloques.isArray()) {
                    for (JsonNode bloque : bloques) {
                        ocupados.add(new PeriodoOcupadoDTO(
                                parsearInstante(bloque.path("start")),
                                parsearInstante(bloque.path("end"))
                        ));
                    }
                }
                resultado.add(new DisponibilidadCalendarioDTO(id, ocupados));
            });
        }
        return resultado;
    }

    /** Desconecta la cuenta Calendar (elimina los tokens cifrados). */
    public void desconectar(MFuente fuente) {
        fuente.setAccessTokenCifrado(null);
        fuente.setRefreshTokenCifrado(null);
        fuente.setExpiraEn(null);
        fuente.setGmailScopeConcedido(null);
        fuentes.save(fuente);
    }

    /** Devuelve una fuente Calendar por id perteneciente al usuario, o null si no existe o no es Calendar. */
    public MFuente buscarFuentePropia(String idFuente, String idUsuario) {
        return fuentes.findByIdFuenteAndUsuario_IdUsuario(idFuente, idUsuario)
                .filter(f -> "CALENDARIO".equalsIgnoreCase(f.getTipo()))
                .orElse(null);
    }

    private String obtenerCorreoGoogle(String accessToken) throws IOException {
        JsonNode userInfo = respuestaJson(clienteHttp().get()
                .uri("https://www.googleapis.com/oauth2/v2/userinfo")
                .headers(h -> h.setBearerAuth(accessToken)), JsonNode.class);
        String correo = userInfo == null ? "" : userInfo.path("email").asText("").trim();
        if (correo.isBlank()) throw new IllegalArgumentException("Google no devolvió la dirección de la cuenta.");
        return correo;
    }

    /** Devuelve la primera fuente Calendar conectada del usuario, o null. */
    public MFuente buscarFuenteConectada(String idUsuario) {
        return fuentes.findByUsuario_IdUsuario(idUsuario).stream()
                .filter(f -> "CALENDARIO".equalsIgnoreCase(f.getTipo()) && f.tieneConexionCalendar())
                .findFirst()
                .orElse(null);
    }

    private EventoCalendarioDTO mapearEvento(JsonNode respuesta, String calendarioId) {
        if (respuesta == null) {
            throw new RestClientException("Google Calendar no devolvió datos del evento.");
        }
        String id = respuesta.path("id").asText("");
        JsonNode inicio = respuesta.path("start");
        JsonNode fin = respuesta.path("end");
        return new EventoCalendarioDTO(
                id,
                calendarioId,
                respuesta.path("summary").asText("Sin título"),
                respuesta.path("description").asText(""),
                parsearInstante(inicio),
                parsearInstante(fin),
                inicio.path("timeZone").asText("UTC"),
                respuesta.path("status").asText("confirmado"),
                respuesta.path("creator").path("email").asText(""),
                respuesta.path("organizer").path("email").asText(""),
                respuesta.path("htmlLink").asText("")
        );
    }

    private Instant parsearInstante(JsonNode nodo) {
        if (nodo == null || nodo.isMissingNode() || nodo.isNull()) return null;
        String texto = nodo.asText("");
        if (texto.isBlank()) return null;
        try {
            return Instant.parse(texto);
        } catch (Exception error) {
            return null;
        }
    }

    private GoogleOAuthTokenDTO renovarToken(String refreshToken, SGmailMensajes.CredencialesOAuth credenciales) {
        var formulario = new java.util.LinkedHashMap<String, String>();
        formulario.put("client_id", credenciales.clientId());
        formulario.put("client_secret", credenciales.clientSecret());
        formulario.put("refresh_token", refreshToken);
        formulario.put("grant_type", "refresh_token");
        return respuestaJson(clienteHttp().post().uri(URL_TOKEN_GOOGLE)
                .contentType(org.springframework.http.MediaType.APPLICATION_FORM_URLENCODED)
                .body(formulario), GoogleOAuthTokenDTO.class);
    }

    /** Cifra un valor con AES-GCM (delegado a SGmailMensajes, que concentra la clave). */
    public String cifrar(String valor, String secreto) throws GeneralSecurityException {
        return servicioGmail.cifrar(valor, secreto);
    }

    /** Descifra un valor producido por {@link #cifrar}. */
    public String descifrar(String valor, String secreto) throws GeneralSecurityException {
        return servicioGmail.descifrar(valor, secreto);
    }

    private SGmailMensajes.CredencialesOAuth credenciales() throws IOException {
        return servicioGmail.resolverCredenciales();
    }

    /** Respuesta tipada del endpoint OAuth token de Google. */
    public record GoogleOAuthTokenDTO(
            String accessToken,
            String refreshToken,
            Long expiresIn,
            String scope
    ) { }

    /** Excepción lanzada cuando una cuenta Calendar requiere reconexión. */
    public static class CuentaCalendarRequiereReconectarException extends IllegalStateException {
        private static final long serialVersionUID = 1L;
    }
}
