package com.luisda.fin_app_back.DTO;

/** Datos seguros para mostrar una cuenta de Google Calendar vinculada. */
public record CalendarioConexionDTO(
        String id,
        String email,
        String expiraEn
) { }
