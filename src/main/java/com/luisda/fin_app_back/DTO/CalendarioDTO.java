package com.luisda.fin_app_back.DTO;

/** Datos seguros para mostrar un calendario de Google vinculado. */
public record CalendarioDTO(
        String id,
        String nombre,
        String descripcion,
        String zonaHoraria,
        boolean principal
) { }
