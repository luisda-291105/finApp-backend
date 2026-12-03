package com.luisda.fin_app_back.DTO;

import java.time.LocalDateTime;

/**
 * Vista pública de una credencial: nunca incluye la contraseña ni el material cifrado.
 * {@code recurso} es el identificador principal derivado de nombre, dominio o IP.
 */
public record CredencialDTO(
        String idCredencial,
        String imagen,
        String recurso,
        String nombre,
        String dominio,
        String ip,
        String usuario,
        LocalDateTime fechaCreacion,
        LocalDateTime fechaActualizacion) {
}
