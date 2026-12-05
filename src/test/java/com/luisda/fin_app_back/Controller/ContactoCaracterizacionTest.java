package com.luisda.fin_app_back.Controller;

import com.luisda.fin_app_back.Model.MContacto;
import com.luisda.fin_app_back.Model.MUsuario;
import com.luisda.fin_app_back.Repository.IContacto;
import com.luisda.fin_app_back.Repository.IUsuario;
import com.luisda.fin_app_back.Services.JwtTokenService;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.test.web.servlet.MockMvc;

import jakarta.servlet.http.Cookie;
import java.time.LocalDate;
import java.util.UUID;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** Caracteriza el aislamiento entre dos usuarios para rutas de contactos existentes en Spring. */
@SpringBootTest(properties = {
        "finapp.jwt.secret=MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        "finapp.jwt.cookie-secure=false"
})
@AutoConfigureMockMvc
class ContactoCaracterizacionTest {
    private static final String SUFIJO = UUID.randomUUID().toString();

    @Autowired private MockMvc mockMvc;
    @Autowired private IUsuario usuarios;
    @Autowired private IContacto contactos;
    @Autowired private JwtTokenService tokens;

    private MUsuario propietario;
    private MUsuario otroUsuario;
    private MContacto propio;
    private MContacto ajeno;

    @BeforeEach
    void prepararFixtureDosUsuariosYContactos() {
        propietario = crearUsuario("propietario");
        otroUsuario = crearUsuario("otro");
        usuarios.saveAndFlush(propietario);
        usuarios.saveAndFlush(otroUsuario);
        propio = crearContacto("propio", propietario, "Contacto propio", "nota-propia", "3001112222");
        ajeno = crearContacto("ajeno", otroUsuario, "Contacto ajeno", "nota-ajena", "3003334444");
        contactos.saveAndFlush(propio);
        contactos.saveAndFlush(ajeno);
    }

    @AfterEach
    void limpiarFixture() {
        if (propio != null) contactos.deleteById(propio.getIdContacto());
        if (ajeno != null) contactos.deleteById(ajeno.getIdContacto());
        if (propietario != null) usuarios.deleteById(propietario.getIdUsuario());
        if (otroUsuario != null) usuarios.deleteById(otroUsuario.getIdUsuario());
    }

    @Test
    void fixtureListaSoloContactosDelUsuarioAutenticado() throws Exception {
        mockMvc.perform(get("/contacto").cookie(cookiePropietario()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(1))
                .andExpect(jsonPath("$[0].idContacto").value(propio.getIdContacto()));
    }

    @Test
    void rutaDeOtroUsuarioNoPermiteConsultarSusContactos() throws Exception {
        mockMvc.perform(get("/contacto/usuario/{idUsuario}", otroUsuario.getIdUsuario())
                        .cookie(cookiePropietario()))
                .andExpect(status().isForbidden());
    }

    @Test
    void detalleDeContactoAjenoSeOcultaComoNoEncontrado() throws Exception {
        mockMvc.perform(get("/contacto/id/{idContacto}", ajeno.getIdContacto())
                        .cookie(cookiePropietario()))
                .andExpect(status().isNotFound());
    }

    @Test
    void busquedasPorNombreNotaYTelefonoNoRevelanCoincidenciasAjenas() throws Exception {
        mockMvc.perform(get("/contacto/nombre/{nombre}", ajeno.getNombre()).cookie(cookiePropietario()))
                .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(0));
        mockMvc.perform(get("/contacto/nota/{nota}", ajeno.getNotas()).cookie(cookiePropietario()))
                .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(0));
        mockMvc.perform(get("/contacto/telefono/{telefono}", ajeno.getTelefono()).cookie(cookiePropietario()))
                .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(0));
        mockMvc.perform(get("/contacto/nombre/{nombre}", propio.getNombre()).cookie(cookiePropietario()))
                .andExpect(status().isOk()).andExpect(jsonPath("$[0].idContacto").value(propio.getIdContacto()));
        mockMvc.perform(get("/contacto/nota/{nota}", propio.getNotas()).cookie(cookiePropietario()))
                .andExpect(status().isOk()).andExpect(jsonPath("$[0].idContacto").value(propio.getIdContacto()));
        mockMvc.perform(get("/contacto/telefono/{telefono}", propio.getTelefono()).cookie(cookiePropietario()))
                .andExpect(status().isOk()).andExpect(jsonPath("$[0].idContacto").value(propio.getIdContacto()));
    }

    private Cookie cookiePropietario() {
        return new Cookie(JwtTokenService.COOKIE_NAME, tokens.emitir(propietario.getIdUsuario()));
    }

    private MUsuario crearUsuario(String tipo) {
        MUsuario usuario = new MUsuario();
        usuario.setIdUsuario(UUID.randomUUID().toString());
        usuario.setNombre("Caracterizacion " + tipo + " " + SUFIJO);
        usuario.setCorreo(tipo + "-" + SUFIJO + "@example.test");
        usuario.setTelefono("+573" + String.format("%09d", Integer.toUnsignedLong((tipo + SUFIJO).hashCode()) % 1_000_000_000L));
        usuario.setContrasena("hash-de-prueba");
        usuario.setFechaCreacion(LocalDate.now());
        return usuario;
    }

    private MContacto crearContacto(String tipo, MUsuario usuario, String nombre, String nota, String telefono) {
        MContacto contacto = new MContacto();
        contacto.setIdContacto(UUID.randomUUID().toString());
        contacto.setUsuario(usuario);
        contacto.setNombre(nombre + " " + tipo + " " + SUFIJO);
        contacto.setNotas(nota);
        contacto.setTelefono(telefono);
        return contacto;
    }
}
