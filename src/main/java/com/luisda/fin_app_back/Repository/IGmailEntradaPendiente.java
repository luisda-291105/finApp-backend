package com.luisda.fin_app_back.Repository;

import com.luisda.fin_app_back.Model.MGmailEntradaPendiente;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.time.Instant;
import java.util.List;

/** Acceso a la cola de correos Gmail en espera de procesarse uno por uno. */
public interface IGmailEntradaPendiente extends JpaRepository<MGmailEntradaPendiente, String> {

    /** Entradas en espera, las más antiguas primero. */
    List<MGmailEntradaPendiente> findTop200ByEstadoOrderByFechaCreacionAsc(String estado);

    /** Entradas disponibles, incluyendo filas antiguas que aún no tenían fecha de reintento. */
    @Query("SELECT e FROM MGmailEntradaPendiente e WHERE e.estado = :estado "
            + "AND (e.proximaEjecucionEn IS NULL OR e.proximaEjecucionEn <= :ahora) "
            + "ORDER BY e.fechaCreacion ASC")
    List<MGmailEntradaPendiente> buscarDisponibles(@Param("estado") String estado,
                                                   @Param("ahora") Instant ahora,
                                                   Pageable limite);

    /** Entradas marcadas en error terminal (para inspección). */
    List<MGmailEntradaPendiente> findTop50ByEstadoOrderByFechaUltimoIntentoDesc(String estado);

    /** Indica si un mensaje ya está en la cola de la cuenta. */
    boolean existsByCuenta_IdFuenteAndGoogleMessageId(String idFuente, String googleMessageId);

    /** Deduplica entregas repetidas de Pub/Sub, incluso después de procesar la notificación. */
    boolean existsByCuenta_IdFuenteAndHistoryId(String idFuente, String historyId);

    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE MGmailEntradaPendiente e SET e.estado = :procesando, e.fechaUltimoIntento = :ahora "
            + "WHERE e.id = :id AND e.estado = :enEspera "
            + "AND (e.proximaEjecucionEn IS NULL OR e.proximaEjecucionEn <= :ahora)")
    int reclamarAtomico(@Param("id") String id, @Param("enEspera") String enEspera,
                        @Param("procesando") String procesando, @Param("ahora") Instant ahora);

    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE MGmailEntradaPendiente e SET e.estado = :enEspera, e.proximaEjecucionEn = :ahora "
            + "WHERE e.estado = :procesando AND (e.fechaUltimoIntento IS NULL OR e.fechaUltimoIntento <= :limite)")
    int recuperarAtascadas(@Param("procesando") String procesando, @Param("enEspera") String enEspera,
                           @Param("ahora") Instant ahora, @Param("limite") Instant limite);

    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE MGmailEntradaPendiente e SET e.estado = :enEspera, e.intentos = 0, "
            + "e.proximaEjecucionEn = :ahora WHERE e.cuenta.idFuente = :idFuente AND e.estado = :error")
    int reintentarErroresCuenta(@Param("idFuente") String idFuente, @Param("error") String error,
                                @Param("enEspera") String enEspera, @Param("ahora") Instant ahora);

    /** Retiene por un plazo limitado los marcadores de notificaciones procesadas para deduplicar reentregas. */
    long deleteByEstadoAndFechaCreacionBefore(String estado, Instant limite);

    /** Elimina toda la cola de una cuenta (al desconectar o borrar la cuenta). */
    void deleteByCuenta_IdFuente(String idFuente);

    /** Cuenta las entradas de una cuenta en un estado concreto (para el panel de estado). */
    long countByCuenta_IdFuenteAndEstado(String idFuente, String estado);

    /** Últimas entradas en error terminal de una cuenta, la más reciente primero. */
    List<MGmailEntradaPendiente> findTop5ByCuenta_IdFuenteAndEstadoOrderByFechaUltimoIntentoDesc(
            String idFuente, String estado);
}
