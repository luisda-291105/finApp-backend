package com.luisda.fin_app_back.DTO;

import java.time.Instant;

/** Solicitud para crear o editar un evento de Google Calendar. */
public record SolicitudEventoCalendarioDTO(
        String calendarioId,
        String titulo,
        String descripcion,
        Instant inicio,
        Instant fin,
        String zonaHoraria
) { }
