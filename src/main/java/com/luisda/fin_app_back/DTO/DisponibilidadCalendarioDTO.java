package com.luisda.fin_app_back.DTO;

import java.util.List;

/** Disponibilidad de un calendario en un intervalo de tiempo. */
public record DisponibilidadCalendarioDTO(
        String calendarioId,
        List<PeriodoOcupadoDTO> ocupados
) { }
