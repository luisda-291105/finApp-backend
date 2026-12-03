package com.luisda.fin_app_back.Controller;

import com.luisda.fin_app_back.Model.MCredencial;
import com.luisda.fin_app_back.Model.MUsuario;
import com.luisda.fin_app_back.Repository.ICredencial;
import com.luisda.fin_app_back.Repository.IUsuario;
import com.luisda.fin_app_back.Services.JwtTokenService;
import com.luisda.fin_app_back.Services.SAlmacenamientoCifrado;
import com.luisda.fin_app_back.Services.SUsuario;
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

import java.time.LocalDate;
import java.util.Optional;
import java.util.UUID;

import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.not;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** Verifica de extremo a extremo el ciclo de vida, el cifrado y el aislamiento de credenciales. */
@SpringBootTest(properties = {
        "finapp.jwt.secret=MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
})
@AutoConfigureMockMvc
class CCredencialIntegracionTest {
    private static final String ORIGEN = "http://localhost:5173";

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private JwtTokenService tokens;

    @Autowired
    private IUsuario usuarios;

    @Autowired
    private ICredencial credenciales;

    @Autowired
    private SAlmacenamientoCifrado cifrado;

    @Autowired
    private SUsuario servicioUsuarios;

    private String propietario;
    private String ajeno;
    private Cookie sesionPropietario;
    private Cookie sesionAjeno;

    @BeforeEach
    void preparar() {
        propietario = UUID.randomUUID().toString();
        ajeno = UUID.randomUUID().toString();
        usuarios.save(usuario(propietario));
        usuarios.save(usuario(ajeno));
        sesionPropietario = new Cookie(JwtTokenService.COOKIE_NAME, tokens.emitir(propietario));
        sesionAjeno = new Cookie(JwtTokenService.COOKIE_NAME, tokens.emitir(ajeno));
    }

    @AfterEach
    void limpiar() {
        credenciales.deleteAll(credenciales.findByUsuario_IdUsuarioOrderByRecursoAsc(propietario));
        credenciales.deleteAll(credenciales.findByUsuario_IdUsuarioOrderByRecursoAsc(ajeno));
        usuarios.deleteById(propietario);
        usuarios.deleteById(ajeno);
    }

    private MUsuario usuario(String id) {
        MUsuario usuario = new MUsuario();
        usuario.setIdUsuario(id);
        usuario.setNombre("Usuario " + id);
        usuario.setContrasena("hash-de-prueba");
        usuario.setFechaCreacion(LocalDate.now());
        return usuario;
    }

    private String crearCredencial() throws Exception {
        MvcResult resultado = mockMvc.perform(post("/credencial")
                        .cookie(sesionPropietario)
                        .header(HttpHeaders.ORIGIN, ORIGEN)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"imagen\":\"https://example.com/logo.png\","
                                + "\"nombre\":\"Servidor principal\",\"dominio\":\"Servidor.Example.com\","
                                + "\"ip\":\"10.0.0.5\",\"usuario\":\"admin\","
                                + "\"contrasena\":\"clave-super-secreta\"}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.recurso").value("Servidor principal"))
                .andExpect(jsonPath("$.nombre").value("Servidor principal"))
                .andExpect(jsonPath("$.dominio").value("Servidor.Example.com"))
                .andExpect(jsonPath("$.ip").value("10.0.0.5"))
                .andExpect(jsonPath("$.contrasena").doesNotExist())
                .andReturn();
        com.fasterxml.jackson.databind.JsonNode cuerpo = new com.fasterxml.jackson.databind.ObjectMapper()
                .readTree(resultado.getResponse().getContentAsString());
        return cuerpo.get("idCredencial").asText();
    }

    @Test
    void elCicloCompletoProtegeElSecretoYAislaALosUsuarios() throws Exception {
        String id = crearCredencial();

        Optional<MCredencial> guardada = credenciales.findById(id);
        assertTrue(guardada.isPresent());
        assertFalse(guardada.get().getSecretoCifrado().contains("clave-super-secreta"));
        assertEquals("clave-super-secreta", cifrado.descifrar(guardada.get().getSecretoCifrado()));

        mockMvc.perform(get("/credencial").cookie(sesionPropietario))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].idCredencial").value(id))
                .andExpect(jsonPath("$[0].contrasena").doesNotExist())
                .andExpect(jsonPath("$[0].secretoCifrado").doesNotExist())
                .andExpect(jsonPath("$[0].secreto_cifrado").doesNotExist());

        mockMvc.perform(get("/credencial/buscar").param("termino", "servidor").cookie(sesionPropietario))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].idCredencial").value(id));

        mockMvc.perform(get("/credencial/buscar").param("termino", "example.com").cookie(sesionPropietario))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].idCredencial").value(id));

        mockMvc.perform(get("/credencial/buscar").param("termino", "10.0.0.5").cookie(sesionPropietario))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].idCredencial").value(id));

        mockMvc.perform(get("/credencial/{id}/contrasena", id).cookie(sesionPropietario))
                .andExpect(status().isOk())
                .andExpect(header().string(HttpHeaders.CACHE_CONTROL, containsString("no-store")))
                .andExpect(jsonPath("$.contrasena").value("clave-super-secreta"));

        mockMvc.perform(get("/credencial/{id}/contrasena", id).cookie(sesionAjeno))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.mensaje", not(containsString("clave-super-secreta"))));

        mockMvc.perform(get("/credencial/{id}", id).cookie(sesionAjeno))
                .andExpect(status().isNotFound());

        mockMvc.perform(put("/credencial/{id}", id)
                        .cookie(sesionPropietario)
                        .header(HttpHeaders.ORIGIN, ORIGEN)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"nombre\":\"Servidor principal\",\"dominio\":\"Servidor.Example.com\","
                                + "\"ip\":\"10.0.0.6\",\"usuario\":\"root\",\"imagen\":\"\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.usuario").value("root"))
                .andExpect(jsonPath("$.ip").value("10.0.0.6"))
                .andExpect(jsonPath("$.imagen").doesNotExist());

        mockMvc.perform(get("/credencial/{id}/contrasena", id).cookie(sesionPropietario))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.contrasena").value("clave-super-secreta"));

        mockMvc.perform(put("/credencial/{id}", id)
                        .cookie(sesionPropietario)
                        .header(HttpHeaders.ORIGIN, ORIGEN)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"nombre\":\"Servidor principal\",\"contrasena\":\"\"}"))
                .andExpect(status().isBadRequest());

        mockMvc.perform(delete("/credencial/{id}", id)
                        .cookie(sesionPropietario)
                        .header(HttpHeaders.ORIGIN, ORIGEN))
                .andExpect(status().isOk());

        mockMvc.perform(get("/credencial/{id}/contrasena", id).cookie(sesionPropietario))
                .andExpect(status().isNotFound());
        assertTrue(credenciales.findById(id).isEmpty());
    }

    @Test
    void eliminarLaCuentaRetiraSusCredenciales() throws Exception {
        String id = crearCredencial();

        servicioUsuarios.eliminar(propietario);

        assertTrue(credenciales.findById(id).isEmpty());
        assertTrue(usuarios.findById(propietario).isEmpty());
        mockMvc.perform(get("/credencial/{id}/contrasena", id).cookie(sesionPropietario))
                .andExpect(status().isNotFound());
    }

    @Test
    void unDuplicadoExactoSeRechazaCon409() throws Exception {
        crearCredencial();

        mockMvc.perform(post("/credencial")
                        .cookie(sesionPropietario)
                        .header(HttpHeaders.ORIGIN, ORIGEN)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"imagen\":\"https://example.com/logo.png\","
                                + "\"nombre\":\"Servidor principal\",\"dominio\":\"servidor.example.com\","
                                + "\"ip\":\"10.0.0.5\",\"usuario\":\"admin\","
                                + "\"contrasena\":\"clave-super-secreta\"}"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.codigo").value("DUPLICADO_EXACTO"))
                .andExpect(jsonPath("$.duplicados[0].nombre").value("Servidor principal"))
                .andExpect(jsonPath("$.duplicados[0].contrasena").doesNotExist())
                .andExpect(jsonPath("$.mensaje", not(containsString("clave-super-secreta"))));

        assertEquals(1, credenciales.findByUsuario_IdUsuarioOrderByRecursoAsc(propietario).size());
    }

    @Test
    void unCasiDuplicadoRequiereConfirmacionParaGuardarse() throws Exception {
        crearCredencial();

        mockMvc.perform(post("/credencial")
                        .cookie(sesionPropietario)
                        .header(HttpHeaders.ORIGIN, ORIGEN)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"imagen\":\"https://example.com/logo.png\","
                                + "\"nombre\":\"Servidor principal\",\"dominio\":\"servidor.example.com\","
                                + "\"ip\":\"10.0.0.5\",\"usuario\":\"root\","
                                + "\"contrasena\":\"clave-super-secreta\"}"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.codigo").value("CASI_DUPLICADO"))
                .andExpect(jsonPath("$.diferencias[0]").value("usuario"));

        assertEquals(1, credenciales.findByUsuario_IdUsuarioOrderByRecursoAsc(propietario).size());

        mockMvc.perform(post("/credencial")
                        .param("confirmarDuplicado", "true")
                        .cookie(sesionPropietario)
                        .header(HttpHeaders.ORIGIN, ORIGEN)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"imagen\":\"https://example.com/logo.png\","
                                + "\"nombre\":\"Servidor principal\",\"dominio\":\"servidor.example.com\","
                                + "\"ip\":\"10.0.0.5\",\"usuario\":\"root\","
                                + "\"contrasena\":\"clave-super-secreta\"}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.usuario").value("root"));

        assertEquals(2, credenciales.findByUsuario_IdUsuarioOrderByRecursoAsc(propietario).size());
    }

    @Test
    void dosDiferenciasGuardanLaCredencialComoNueva() throws Exception {
        crearCredencial();

        mockMvc.perform(post("/credencial")
                        .cookie(sesionPropietario)
                        .header(HttpHeaders.ORIGIN, ORIGEN)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"imagen\":\"https://example.com/logo.png\","
                                + "\"nombre\":\"Servidor principal\",\"dominio\":\"servidor.example.com\","
                                + "\"ip\":\"10.0.0.6\",\"usuario\":\"root\","
                                + "\"contrasena\":\"clave-super-secreta\"}"))
                .andExpect(status().isCreated());

        assertEquals(2, credenciales.findByUsuario_IdUsuarioOrderByRecursoAsc(propietario).size());
    }

    @Test
    void unaImagenInvalidaImpideCrearLaCredencial() throws Exception {
        mockMvc.perform(post("/credencial")
                        .cookie(sesionPropietario)
                        .header(HttpHeaders.ORIGIN, ORIGEN)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"imagen\":\"javascript:alert(1)\",\"recurso\":\"recurso\","
                                + "\"contrasena\":\"clave\"}"))
                .andExpect(status().isBadRequest());

        assertTrue(credenciales.findByUsuario_IdUsuarioOrderByRecursoAsc(propietario).isEmpty());
    }
}
