package com.luisda.fin_app_back.DTO;

import java.time.Instant;

/** Datos seguros de un evento de Google Calendar. */
public record EventoCalendarioDTO(
        String id,
        String calendarioId,
        String titulo,
        String descripcion,
        Instant inicio,
        Instant fin,
        String zonaHoraria,
        String estado,
        String creador,
        String organizador,
        String enlaceHtml
) { }
