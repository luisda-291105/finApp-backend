package com.luisda.fin_app_back.Services;

import com.luisda.fin_app_back.DTO.CredencialSolicitudDTO;
import com.luisda.fin_app_back.Model.MCredencial;
import com.luisda.fin_app_back.Model.MUsuario;
import com.luisda.fin_app_back.Repository.ICredencial;
import com.luisda.fin_app_back.Repository.IUsuario;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.time.LocalDateTime;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class SCredencialTest {
    private static final String USUARIO = "usuario-1";
    private static final String SECRETO_CIFRADO = "secreto-de-pruebas-credenciales-0123456789";
    private static final String PNG_UNO_POR_UNO =
            "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
                    + "YPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==";

    private ICredencial credenciales;
    private IUsuario usuarios;
    private SAlmacenamientoCifrado cifrado;
    private SCredencial servicio;

    @BeforeEach
    void preparar() {
        credenciales = mock(ICredencial.class);
        usuarios = mock(IUsuario.class);
        cifrado = new SAlmacenamientoCifrado(SECRETO_CIFRADO);
        servicio = new SCredencial(credenciales, usuarios, cifrado);
        MUsuario usuario = new MUsuario();
        usuario.setIdUsuario(USUARIO);
        when(usuarios.findById(USUARIO)).thenReturn(Optional.of(usuario));
        when(credenciales.save(any(MCredencial.class))).thenAnswer(invocacion -> invocacion.getArgument(0));
    }

    private CredencialSolicitudDTO solicitud(String imagen, String usuario, String contrasena) {
        return new CredencialSolicitudDTO(imagen, "servidor.local", usuario, contrasena);
    }

    private MCredencial existente() throws Exception {
        MCredencial credencial = new MCredencial();
        credencial.setIdCredencial("credencial-1");
        credencial.setRecurso("servidor.local");
        credencial.setUsuarioAcceso("admin");
        credencial.setImagen("https://cdn.example.com/logo.png");
        credencial.setSecretoCifrado(cifrado.cifrar("clave-anterior"));
        credencial.setFechaCreacion(LocalDateTime.now().minusDays(1));
        credencial.setFechaActualizacion(LocalDateTime.now().minusDays(1));
        when(credenciales.findByIdCredencialAndUsuario_IdUsuario("credencial-1", USUARIO))
                .thenReturn(Optional.of(credencial));
        return credencial;
    }

    @Test
    void crearCifraLaContrasenaYNuncaLaGuardaEnTextoPlano() {
        MCredencial creada = servicio.crear(USUARIO, solicitud(PNG_UNO_POR_UNO, "admin", "clave-secreta"));

        assertFalse(creada.getSecretoCifrado().contains("clave-secreta"));
        assertEquals("servidor.local", creada.getRecurso());
        assertEquals("admin", creada.getUsuarioAcceso());
        assertEquals(PNG_UNO_POR_UNO, creada.getImagen());
        verify(credenciales).save(any(MCredencial.class));
    }

    @Test
    void crearPermiteUsuarioYContrasenaOpcionales() {
        MCredencial sinUsuarioNiClave = servicio.crear(USUARIO, solicitud(null, null, null));

        assertEquals("", sinUsuarioNiClave.getUsuarioAcceso());
        assertTrue(sinUsuarioNiClave.getSecretoCifrado() != null && !sinUsuarioNiClave.getSecretoCifrado().isBlank());
    }

    @Test
    void crearRechazaImagenesQueNoCoincidenConSuTipo() {
        String pngFalso = "data:image/png;base64," + java.util.Base64.getEncoder().encodeToString("no-es-png".getBytes());
        assertThrows(IllegalArgumentException.class,
                () -> servicio.crear(USUARIO, solicitud(pngFalso, "admin", "clave")));
        assertFalse(SCredencial.esImagenValida("javascript:alert(1)"));
    }

    @Test
    void actualizarSinContrasenaConservaLaAnteriorYRetiraLaImagen() throws Exception {
        existente();
        MCredencial actualizada = servicio.actualizar("credencial-1", USUARIO,
                new CredencialSolicitudDTO("", "otro.local", "root", null));

        assertEquals("otro.local", actualizada.getRecurso());
        assertEquals("root", actualizada.getUsuarioAcceso());
        assertNull(actualizada.getImagen());
        assertEquals("clave-anterior", cifrado.descifrar(actualizada.getSecretoCifrado()));
    }

    @Test
    void actualizarConContrasenaVaciaSeRechaza() throws Exception {
        existente();
        assertThrows(IllegalArgumentException.class, () -> servicio.actualizar("credencial-1", USUARIO,
                new CredencialSolicitudDTO(null, "servidor.local", "admin", "")));
    }

    @Test
    void revelarDevuelveLaContrasenaSoloAlPropietario() throws Exception {
        existente();
        assertEquals(Optional.of("clave-anterior"), servicio.revelar("credencial-1", USUARIO));
        assertTrue(servicio.revelar("credencial-1", "otro").isEmpty());
    }

    @Test
    void eliminarSoloAfectaCredencialesPropias() throws Exception {
        existente();
        assertTrue(servicio.eliminar("credencial-1", USUARIO));
        verify(credenciales).delete(any(MCredencial.class));
        assertFalse(servicio.eliminar("ajena", USUARIO));
    }

    @Test
    void crearGuardaNombreDominioEIpSeparados() {
        MCredencial creada = servicio.crear(USUARIO, new CredencialSolicitudDTO(
                null, null, "Servidor principal", "servidor.example.com", "10.0.0.5", "admin", "clave"));

        assertEquals("Servidor principal", creada.getNombre());
        assertEquals("servidor.example.com", creada.getDominio());
        assertEquals("10.0.0.5", creada.getIp());
        assertEquals("Servidor principal", creada.getRecurso());
    }

    @Test
    void elRecursoDerivadoUsaDominioOCuandoNoHayNombre() {
        MCredencial soloDominio = servicio.crear(USUARIO, new CredencialSolicitudDTO(
                null, null, null, "example.com", null, null, null));
        assertEquals("example.com", soloDominio.getRecurso());
        assertEquals("", soloDominio.getNombre());

        MCredencial soloIp = servicio.crear(USUARIO, new CredencialSolicitudDTO(
                null, null, null, null, "10.0.0.5", null, null));
        assertEquals("10.0.0.5", soloIp.getRecurso());
        assertEquals("10.0.0.5", soloIp.getIp());
    }

    @Test
    void exigeAlMenosUnIdentificadorEntreNombreDominioEIp() {
        assertThrows(IllegalArgumentException.class, () -> servicio.crear(USUARIO,
                new CredencialSolicitudDTO(null, null, " ", "", "", null, null)));
    }

    @Test
    void actualizarPuedeCambiarSoloElDominioOLaDireccionIp() throws Exception {
        MCredencial existente = existente();
        existente.setNombre("Servidor principal");
        existente.setDominio("anterior.example.com");
        existente.setIp("10.0.0.5");

        MCredencial actualizada = servicio.actualizar("credencial-1", USUARIO,
                new CredencialSolicitudDTO(null, null, null, "nuevo.example.com", "10.0.0.6", null, null));

        assertEquals("Servidor principal", actualizada.getNombre());
        assertEquals("nuevo.example.com", actualizada.getDominio());
        assertEquals("10.0.0.6", actualizada.getIp());
    }
}
