package com.luisda.fin_app_back.Services;

import com.luisda.fin_app_back.Model.MFuente;
import com.luisda.fin_app_back.Model.MGmailEntradaPendiente;
import com.luisda.fin_app_back.Repository.IGmailEntradaPendiente;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

/**
 * @uso               Gestiona la cola en espera de los correos entrantes de Gmail
 * @capa              Servicio
 * @responsabilidades Encolar cada mensaje entrante (o notificación de llegada), reclamar entradas
 *                    para procesarlas de a una y registrar reintentos con backoff
 * @datos             Filas de gmail_entrada_pendiente (estado, intentos, ultimo_error)
 * @dependencias      IGmailEntradaPendiente
 * @usadoPor          CGmail (webhook Pub/Sub, activación de watch, worker y sincronizaciones)
 */
@Service
public class SGmailEntradas {

    /** Intentos máximos antes de dejar la entrada en error terminal para inspección. */
    static final int MAX_INTENTOS = 5;
    /** Backoff base entre reintentos: 30 s, 60 s, 120 s, 240 s, 480 s. */
    private static final long BACKOFF_BASE_MS = 30000L;
    /** Antigüedad máxima de una entrada en PROCESANDO antes de devolverla a la cola. */
    private static final long PROCESANDO_ATASCADA_MS = 10 * 60 * 1000L;
    private static final int RETENCION_MARCADORES_DIAS = 30;

    private final IGmailEntradaPendiente entradas;

    public SGmailEntradas(IGmailEntradaPendiente entradas) {
        this.entradas = entradas;
    }

    /**
     * Pone un correo entrante en espera, uno por mensaje. Si ya está en la cola de la
     * cuenta se ignora (dedup); el guardado posterior del mensaje es idempotente.
     */
    public void encolarMensaje(MFuente cuenta, String googleMessageId) {
        if (cuenta == null || googleMessageId == null || googleMessageId.isBlank()) return;
        String idMensaje = googleMessageId.trim();
        if (this.entradas.existsByCuenta_IdFuenteAndGoogleMessageId(cuenta.getIdFuente(), idMensaje)) return;
        MGmailEntradaPendiente entrada = nueva(cuenta);
        entrada.setGoogleMessageId(idMensaje);
        try {
            this.entradas.saveAndFlush(entrada);
        } catch (DataIntegrityViolationException duplicada) {
            // Otra entrega pudo encolar el mismo mensaje entre exists y save.
        }
    }

    /** Pone en espera una notificación de llegada (Pub/Sub) aún sin expandir a mensajes. */
    public void encolarNotificacion(MFuente cuenta, String historyId) {
        if (cuenta == null || historyId == null || historyId.isBlank()) return;
        String idHistorial = historyId.trim();
        if (this.entradas.existsByCuenta_IdFuenteAndHistoryId(cuenta.getIdFuente(), idHistorial)) return;
        MGmailEntradaPendiente entrada = nueva(cuenta);
        entrada.setHistoryId(idHistorial);
        try {
            this.entradas.saveAndFlush(entrada);
        } catch (DataIntegrityViolationException duplicada) {
            // Una reentrega concurrente puede crear trabajo repetido; los efectos de historial son idempotentes.
        }
    }

    /**
     * Entradas listas para procesar (en espera y con el backoff vencido), las más antiguas
     * primero. Devuelve a lo sumo {@code limite} entradas.
     */
    @Transactional(readOnly = true)
    public List<MGmailEntradaPendiente> pendientes(int limite) {
        if (limite <= 0) return List.of();
        return this.entradas.buscarDisponibles(MGmailEntradaPendiente.ESTADO_EN_ESPERA,
                Instant.now(), PageRequest.of(0, limite));
    }

    /** Marca la entrada como en procesamiento y anota el inicio del intento. */
    @Transactional
    public boolean reclamar(MGmailEntradaPendiente entrada) {
        Instant ahora = Instant.now();
        int actualizadas = this.entradas.reclamarAtomico(entrada.getId(),
                MGmailEntradaPendiente.ESTADO_EN_ESPERA,
                MGmailEntradaPendiente.ESTADO_PROCESANDO, ahora);
        if (actualizadas == 0) return false;
        entrada.setEstado(MGmailEntradaPendiente.ESTADO_PROCESANDO);
        entrada.setFechaUltimoIntento(ahora);
        return true;
    }

    /**
     * Devuelve a la cola las entradas que quedaron en PROCESANDO por un reinicio o una caída
     * del backend. Solo se recuperan las que llevan más de diez minutos sin avanzar.
     */
    @Transactional
    public void recuperarAtascadas() {
        Instant limite = Instant.now().minusMillis(PROCESANDO_ATASCADA_MS);
        this.entradas.recuperarAtascadas(MGmailEntradaPendiente.ESTADO_PROCESANDO,
                MGmailEntradaPendiente.ESTADO_EN_ESPERA, Instant.now(), limite);
    }

    /** Elimina mensajes procesados y conserva temporalmente el marcador Pub/Sub para deduplicar reentregas. */
    @Transactional
    public void marcarProcesado(MGmailEntradaPendiente entrada) {
        if (entrada.getHistoryId() == null || entrada.getHistoryId().isBlank()) {
            this.entradas.delete(entrada);
            return;
        }
        entrada.setEstado(MGmailEntradaPendiente.ESTADO_PROCESADO);
        entrada.setUltimoError(null);
        entrada.setProximaEjecucionEn(null);
        this.entradas.save(entrada);
    }

    /**
     * Registra un fallo: la entrada vuelve a espera con backoff, o queda en error
     * terminal al agotar los intentos para revisión manual.
     */
    @Transactional
    public void marcarError(MGmailEntradaPendiente entrada, String mensajeError) {
        entrada.setIntentos(entrada.getIntentos() + 1);
        boolean terminal = entrada.getIntentos() >= MAX_INTENTOS;
        entrada.setEstado(terminal ? MGmailEntradaPendiente.ESTADO_ERROR : MGmailEntradaPendiente.ESTADO_EN_ESPERA);
        entrada.setUltimoError(acortar(mensajeError));
        Instant ahora = Instant.now();
        entrada.setFechaUltimoIntento(ahora);
        entrada.setProximaEjecucionEn(terminal ? null : ahora.plusMillis(pausaReintento(entrada.getIntentos())));
        this.entradas.save(entrada);
    }

    /** Reencola los errores terminales de una única cuenta tras una acción del propietario. */
    @Transactional
    public int reintentarErrores(String idFuente) {
        return this.entradas.reintentarErroresCuenta(idFuente, MGmailEntradaPendiente.ESTADO_ERROR,
                MGmailEntradaPendiente.ESTADO_EN_ESPERA, Instant.now());
    }

    /** Elimina marcadores procesados una vez vencida su ventana de deduplicación. */
    @Transactional
    public long purgarProcesadas() {
        return this.entradas.deleteByEstadoAndFechaCreacionBefore(
                MGmailEntradaPendiente.ESTADO_PROCESADO,
                Instant.now().minus(java.time.Duration.ofDays(RETENCION_MARCADORES_DIAS)));
    }

    /** Quita de la cola todo lo pendiente de una cuenta (al desconectar o borrar la cuenta). */
    @Transactional
    public void eliminarPorCuenta(String idFuente) {
        this.entradas.deleteByCuenta_IdFuente(idFuente);
    }

    /** Entradas que agotaron los reintentos y quedaron en error terminal. */
    @Transactional(readOnly = true)
    public List<MGmailEntradaPendiente> enError() {
        return this.entradas.findTop50ByEstadoOrderByFechaUltimoIntentoDesc(MGmailEntradaPendiente.ESTADO_ERROR);
    }

    /**
     * Estado de la cola de una cuenta: cuántos correos están en espera o procesándose,
     * cuántos quedaron en error terminal y el último error registrado.
     */
    @Transactional(readOnly = true)
    public EstadoCola estado(String idFuente) {
        long enEspera = this.entradas.countByCuenta_IdFuenteAndEstado(
                idFuente, MGmailEntradaPendiente.ESTADO_EN_ESPERA);
        long procesando = this.entradas.countByCuenta_IdFuenteAndEstado(
                idFuente, MGmailEntradaPendiente.ESTADO_PROCESANDO);
        long errores = this.entradas.countByCuenta_IdFuenteAndEstado(
                idFuente, MGmailEntradaPendiente.ESTADO_ERROR);
        List<MGmailEntradaPendiente> conError = errores == 0 ? List.of()
                : this.entradas.findTop5ByCuenta_IdFuenteAndEstadoOrderByFechaUltimoIntentoDesc(
                        idFuente, MGmailEntradaPendiente.ESTADO_ERROR);
        String ultimoError = conError.isEmpty() ? null : conError.get(0).getUltimoError();
        Instant ultimoIntento = conError.isEmpty() ? null : conError.get(0).getFechaUltimoIntento();
        return new EstadoCola(enEspera, procesando, errores, ultimoError, ultimoIntento);
    }

    /** Resumen de la cola para una cuenta. */
    public record EstadoCola(long enEspera, long procesando, long errores,
                             String ultimoError, Instant ultimoIntento) {
        /** Indica si el worker todavía tiene correos por procesar. */
        public boolean ocupada() { return enEspera > 0 || procesando > 0; }
    }

    private MGmailEntradaPendiente nueva(MFuente cuenta) {
        MGmailEntradaPendiente entrada = new MGmailEntradaPendiente();
        entrada.setId(UUID.randomUUID().toString());
        entrada.setCuenta(cuenta);
        entrada.setEstado(MGmailEntradaPendiente.ESTADO_EN_ESPERA);
        entrada.setIntentos(0);
        entrada.setFechaCreacion(Instant.now());
        entrada.setProximaEjecucionEn(entrada.getFechaCreacion());
        return entrada;
    }

    private long pausaReintento(int intento) {
        return BACKOFF_BASE_MS * (1L << Math.min(Math.max(intento - 1, 0), 4));
    }

    private String acortar(String mensaje) {
        String detalle = mensaje == null ? "" : mensaje.toLowerCase(java.util.Locale.ROOT);
        if (detalle.contains("quota") || detalle.contains("rate limit") || detalle.contains("429"))
            return "Google limitó temporalmente la sincronización. Se puede reintentar.";
        if (detalle.contains("timeout") || detalle.contains("timed out") || detalle.contains("connect"))
            return "No hubo conexión con Google durante la sincronización. Se puede reintentar.";
        if (detalle.contains("401") || detalle.contains("403") || detalle.contains("token")
                || detalle.contains("authorization") || detalle.contains("autorización"))
            return "Google requiere revisar la autorización de esta cuenta.";
        if (detalle.contains("500") || detalle.contains("502") || detalle.contains("503")
                || detalle.contains("504") || detalle.contains("unavailable"))
            return "Google no pudo completar la sincronización temporalmente.";
        return "No se pudo procesar un correo de esta cuenta. Se puede reintentar.";
    }
}
