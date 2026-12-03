package com.luisda.fin_app_back.DTO;

import java.time.Instant;

/** Periodo ocupado de un calendario consultado por disponibilidad (free/busy). */
public record PeriodoOcupadoDTO(
        Instant inicio,
        Instant fin
) { }
