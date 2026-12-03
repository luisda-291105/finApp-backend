package com.luisda.fin_app_back.DTO;

import java.util.List;

/**
 * Respuesta 409 con la información necesaria para avisar de un duplicado.
 * Nunca incluye usuarios de acceso completos ni contraseñas.
 */
public record DuplicadoCredencialDTO(
        String codigo,
        String mensaje,
        List<String> diferencias,
        List<Coincidencia> duplicados) {

    /** Resumen visible de la credencial existente que coincide. */
    public record Coincidencia(
            String idCredencial,
            String nombre,
            String dominio,
            String ip,
            String usuario) {
    }
}
