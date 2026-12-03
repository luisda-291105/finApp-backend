package com.luisda.fin_app_back.Controller;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.luisda.fin_app_back.Model.MUsuario;
import com.luisda.fin_app_back.Repository.IUsuario;
import com.luisda.fin_app_back.Services.JwtTokenService;
import com.luisda.fin_app_back.Services.SVerificadorContrasena;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.io.Decoders;
import io.jsonwebtoken.security.Keys;
import jakarta.servlet.http.Cookie;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

import javax.crypto.SecretKey;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;

import java.util.Date;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * Caracteriza el contrato de autenticación de la rama Spring migracion-login usando H2.
 * No pretende caracterizar la rama seguridad/refresh-tokens ni el build desplegado.
 */
@SpringBootTest(properties = {
        "finapp.jwt.secret=MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        "finapp.jwt.expiration-seconds=28800",
        "finapp.jwt.inactivity-seconds=1800",
        "finapp.jwt.cookie-secure=true"
})
@AutoConfigureMockMvc
class CUsuarioAutenticacionCaracterizacionTest {
    private static final String CONTRASENA = "Prueba-segura-123";
    private static final String SECRETO = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=";
    private static final SecretKey CLAVE = Keys.hmacShaKeyFor(Decoders.BASE64.decode(SECRETO));
    private static final ObjectMapper JSON = new ObjectMapper();

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private IUsuario usuarios;

    @Autowired
    private SVerificadorContrasena verificador;

    @Autowired
    private JwtTokenService tokens;

    private MUsuario usuario;

    @BeforeEach
    void preparar() {
        String suffix = UUID.randomUUID().toString();
        usuario = new MUsuario();
        usuario.setIdUsuario(suffix);
        usuario.setNombre("Caracterizacion " + suffix);
        usuario.setCorreo("caracterizacion-" + suffix + "@example.test");
        long telefonoSufijo = Integer.toUnsignedLong(suffix.hashCode()) % 1_000_000_000L;
        usuario.setTelefono("+573" + String.format("%09d", telefonoSufijo));
        usuario.setContrasena(verificador.codificar(CONTRASENA));
        usuario.setFechaCreacion(LocalDate.now());
        usuarios.saveAndFlush(usuario);
    }

    @AfterEach
    void limpiar() {
        if (usuario != null && usuarios.existsById(usuario.getIdUsuario())) {
            usuarios.deleteById(usuario.getIdUsuario());
        }
    }

    @Test
    void loginValidoAceptaIdCorreoTelefonoYNombreYEmiteCookieDeSesion() throws Exception {
        for (String identificador : new String[]{
                usuario.getIdUsuario(), usuario.getCorreo(), usuario.getTelefono(), usuario.getNombre()
        }) {
            MvcResult resultado = mockMvc.perform(post("/usuario/login")
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(JSON.writeValueAsBytes(java.util.Map.of(
                                    "identificador", identificador,
                                    "contrasena", CONTRASENA))))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.tipo").value("exito"))
                    .andReturn();

            String setCookie = resultado.getResponse().getHeader(HttpHeaders.SET_COOKIE);
            assertNotNull(setCookie);
            assertTrue(setCookie.startsWith("FINAPP_AUTH="));
            assertTrue(setCookie.contains("HttpOnly"));
            assertTrue(setCookie.contains("Secure"));
            assertTrue(setCookie.contains("Max-Age=28800"));
        }
    }

    @Test
    void contrasenaIncorrectaResponde401() throws Exception {
        mockMvc.perform(post("/usuario/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(JSON.writeValueAsBytes(java.util.Map.of(
                                "identificador", usuario.getIdUsuario(),
                                "contrasena", "incorrecta"))))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.tipo").value("error"));
    }

    @Test
    void sesionConMasDeTreintaMinutosDeInactividadResponde401YExpiraCookie() throws Exception {
        Instant ahora = Instant.now();
        String token = token(usuario.getIdUsuario(), ahora.minus(Duration.ofMinutes(31)),
                ahora.plus(Duration.ofHours(1)), ahora.minus(Duration.ofMinutes(31)));

        MvcResult resultado = mockMvc.perform(get("/usuario/activo")
                        .cookie(new Cookie(JwtTokenService.COOKIE_NAME, token)))
                .andExpect(status().isUnauthorized())
                .andReturn();

        assertCookieExpirada(resultado);
    }

    @Test
    void tokenConExpiracionAbsolutaMayorAOchoHorasResponde401YExpiraCookie() throws Exception {
        Instant expiracion = Instant.now().minus(Duration.ofMinutes(1));
        Instant emitido = expiracion.minus(Duration.ofHours(8));
        String token = token(usuario.getIdUsuario(), emitido, expiracion, Instant.now());

        MvcResult resultado = mockMvc.perform(get("/usuario/activo")
                        .cookie(new Cookie(JwtTokenService.COOKIE_NAME, token)))
                .andExpect(status().isUnauthorized())
                .andReturn();

        assertCookieExpirada(resultado);
    }

    @Test
    void requestActivaRenuevaCookieSinMoverExpiracionAbsoluta() throws Exception {
        Instant ahora = Instant.now();
        Instant expiracionAbsoluta = ahora.plus(Duration.ofHours(6));
        String token = token(usuario.getIdUsuario(), ahora, expiracionAbsoluta, ahora);

        MvcResult resultado = mockMvc.perform(get("/usuario/activo")
                        .cookie(new Cookie(JwtTokenService.COOKIE_NAME, token)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.tipo").value("exito"))
                .andReturn();

        String setCookie = resultado.getResponse().getHeader(HttpHeaders.SET_COOKIE);
        assertNotNull(setCookie);
        assertTrue(setCookie.startsWith("FINAPP_AUTH="));
        assertTrue(setCookie.contains("HttpOnly"));
        String renovado = setCookie.substring("FINAPP_AUTH=".length(), setCookie.indexOf(';'));
        Claims claims = Jwts.parser().verifyWith(CLAVE).build().parseSignedClaims(renovado).getPayload();
        assertEquals(expiracionAbsoluta.toEpochMilli(), claims.get("expiraEn", Long.class));
        assertTrue(claims.get("actividad", Long.class) >= ahora.toEpochMilli());
    }

    @Test
    void logoutRevocaElJtiYExpiraLaCookie() throws Exception {
        String token = tokens.emitir(usuario.getIdUsuario());
        Claims claimsAntes = Jwts.parser().verifyWith(CLAVE).build().parseSignedClaims(token).getPayload();

        MvcResult logout = mockMvc.perform(post("/usuario/logout")
                        .header(HttpHeaders.ORIGIN, "http://localhost:5173")
                        .cookie(new Cookie(JwtTokenService.COOKIE_NAME, token)))
                .andExpect(status().isOk())
                .andReturn();
        assertCookieExpirada(logout);

        mockMvc.perform(get("/usuario/activo")
                        .cookie(new Cookie(JwtTokenService.COOKIE_NAME, token)))
                .andExpect(status().isUnauthorized());
        assertTrue(tokens.estaRevocado(claimsAntes.getId()));
    }

    @Test
    void loginConContrasenaLegacyEnTextoPlanoLaRehashea() throws Exception {
        usuario.setContrasena(CONTRASENA);
        usuarios.saveAndFlush(usuario);

        mockMvc.perform(post("/usuario/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(JSON.writeValueAsBytes(java.util.Map.of(
                                "identificador", usuario.getIdUsuario(),
                                "contrasena", CONTRASENA))))
                .andExpect(status().isOk());

        String almacenada = usuarios.findById(usuario.getIdUsuario()).orElseThrow().getContrasena();
        assertTrue(almacenada.startsWith(SVerificadorContrasena.PREFIJO));
        assertTrue(verificador.verificar(CONTRASENA, almacenada));
    }

    private static String token(String subject, Instant issuedAt, Instant expiration, Instant actividad) {
        return Jwts.builder()
                .subject(subject)
                .id(UUID.randomUUID().toString())
                .issuedAt(Date.from(issuedAt))
                .expiration(Date.from(expiration))
                .claim("expiraEn", expiration.toEpochMilli())
                .claim("actividad", actividad.toEpochMilli())
                .signWith(CLAVE)
                .compact();
    }

    private static void assertCookieExpirada(MvcResult resultado) {
        String setCookie = resultado.getResponse().getHeader(HttpHeaders.SET_COOKIE);
        assertNotNull(setCookie);
        assertTrue(setCookie.startsWith("FINAPP_AUTH="));
        assertTrue(setCookie.contains("Max-Age=0"));
        assertTrue(setCookie.contains("HttpOnly"));
    }
}
