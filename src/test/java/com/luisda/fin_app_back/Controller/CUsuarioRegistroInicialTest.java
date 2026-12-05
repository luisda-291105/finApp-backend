package com.luisda.fin_app_back.Controller;

import com.luisda.fin_app_back.DTO.EstadoRegistroDTO;
import com.luisda.fin_app_back.DTO.RespuestaModalDTO;
import com.luisda.fin_app_back.Services.JwtTokenService;
import com.luisda.fin_app_back.Services.SAccesoAdmin;
import com.luisda.fin_app_back.Services.SIntentosRateLimit;
import com.luisda.fin_app_back.Services.SUsuario;
import com.luisda.fin_app_back.Services.SUsuarioActivo;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/** Cubre el endpoint público que informa si existen cuentas registradas. */
class CUsuarioRegistroInicialTest {
    private SUsuario usuarios;
    private SIntentosRateLimit rateLimit;
    private CUsuario controlador;

    @BeforeEach
    void preparar() {
        usuarios = mock(SUsuario.class);
        rateLimit = mock(SIntentosRateLimit.class);
        controlador = new CUsuario(mock(SUsuarioActivo.class), usuarios,
                mock(JwtTokenService.class), rateLimit, mock(SAccesoAdmin.class));
    }

    @Test
    void estadoDelRegistroEsPublicoYReflejaLaBase() {
        when(usuarios.hayUsuariosRegistrados()).thenReturn(false);

        ResponseEntity<?> respuesta = controlador.hayRegistrados();

        assertEquals(HttpStatus.OK, respuesta.getStatusCode());
        RespuestaModalDTO cuerpo = (RespuestaModalDTO) respuesta.getBody();
        assertNotNull(cuerpo);
        assertEquals("exito", cuerpo.tipo());
        EstadoRegistroDTO datos = (EstadoRegistroDTO) cuerpo.datos();
        assertNotNull(datos);
        assertFalse(datos.hayUsuarios());
    }
}
