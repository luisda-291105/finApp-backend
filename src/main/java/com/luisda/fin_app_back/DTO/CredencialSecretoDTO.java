package com.luisda.fin_app_back.DTO;

/** Respuesta de la consulta explícita de la contraseña. No debe almacenarse en caché. */
public record CredencialSecretoDTO(String idCredencial, String contrasena) {
}
