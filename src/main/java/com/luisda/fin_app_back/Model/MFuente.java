package com.luisda.fin_app_back.Model;

import jakarta.persistence.*;
import com.fasterxml.jackson.annotation.JsonIgnore;

import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;

/**
 * @uso               Representa una fuente externa asociada a un usuario
 * @capa              Modelo
 * @responsabilidades Mantener la identidad, tipo, estado y fecha de la fuente
 * @datos             Identificadores y datos de la cuenta conectada
 * @dependencias      JPA
 * @usadoPor          Modelo y persistencia de fuentes
 */
@Entity
@Table(name = "fuente")
public class MFuente {

    /** Permiso de Gmail que autoriza modificar el correo (mover/restaurar) (RF-23/RF-24). */
    public static final String ALCANCE_GMAIL_MODIFICAR = "https://www.googleapis.com/auth/gmail.modify";

    @Id
    @Column(length = 36, nullable = false)
    private String idFuente;

    @Column(length = 36, nullable = false)
    private String tipo;

    @Column(length = 255, nullable = false)
    private String contenido;

    @Column(nullable = false)
    private boolean estado;

    @Column(nullable = false)
    private LocalDate fechaCreacion;

    // Relación entre clase MFuentes y MUsuario

    @ManyToOne(optional = false)
    @JoinColumn(name = "idUsuario", nullable = false)
    //@JsonManagedReference
    private MUsuario usuario;

    @JsonIgnore
    @Column(name = "access_token_cifrado", columnDefinition = "TEXT")
    private String accessTokenCifrado;

    @JsonIgnore
    @Column(name = "refresh_token_cifrado", columnDefinition = "TEXT")
    private String refreshTokenCifrado;

    @JsonIgnore
    @Column(name = "expira_en")
    private Instant expiraEn;

    @JsonIgnore
    @Column(name = "gmail_history_id", length = 80)
    private String gmailHistoryId;

    @JsonIgnore
    @Column(name = "gmail_watch_expira_en")
    private Instant gmailWatchExpiraEn;

    @JsonIgnore
    @Column(name = "gmail_sincronizado_en")
    private Instant gmailSincronizadoEn;

    /** Fuerza la carga inicial por ventana de retención después de una pérdida de cursor. */
    @JsonIgnore
    @Column(name = "gmail_carga_inicial_pendiente", nullable = false, columnDefinition = "BOOLEAN DEFAULT FALSE")
    private boolean gmailCargaInicialPendiente;

    /** Permiso (scope) realmente concedido por Google al conectar la cuenta Gmail (RF-24). */
    @JsonIgnore
    @Column(name = "gmail_scope_concedido", length = 1000)
    private String gmailScopeConcedido;

    @JsonIgnore
    @OneToMany(mappedBy = "cuenta", cascade = CascadeType.REMOVE, orphanRemoval = true)
    private List<MGmailMensaje> mensajesGmail = new ArrayList<>();

    /** Suscripciones detectadas en los correos de esta cuenta (tabla unificada `suscripcion`). */
    @JsonIgnore
    @OneToMany(mappedBy = "cuenta", cascade = CascadeType.REMOVE, orphanRemoval = true)
    private List<MSuscripcion> suscripciones = new ArrayList<>();

    /** Cola durable de recolección, eliminada junto con la fuente para que no reactive trabajo huérfano. */
    @JsonIgnore
    @OneToMany(mappedBy = "cuenta", cascade = CascadeType.REMOVE, orphanRemoval = true)
    private List<MGmailEntradaPendiente> entradasGmailPendientes = new ArrayList<>();


    public MFuente(String idFuente, String tipo, String contenido, boolean estado, LocalDate fechaCreacion) {
        this.idFuente = idFuente;
        this.tipo = tipo;
        this.contenido = contenido;
        this.estado = estado;
        this.fechaCreacion = fechaCreacion;
    }

    public MFuente() {
    }

    public String getTipo() {
        return tipo;
    }

    public void setTipo(String tipo) {
        this.tipo = tipo;
    }

    public String getIdFuente() {
        return idFuente;
    }

    public void setIdFuente(String idFuente) {
        this.idFuente = idFuente;
    }

    public String getContenido() {
        return contenido;
    }

    public void setContenido(String identificador) {
        this.contenido = identificador;
    }

    public boolean isEstado() {
        return estado;
    }

    public void setEstado(boolean estado) {
        this.estado = estado;
    }

    public LocalDate getFechaCreacion() {
        return fechaCreacion;
    }

    public void setFechaCreacion(LocalDate fechaCreacion) {
        this.fechaCreacion = fechaCreacion;
    }

    public MUsuario getUsuario() { return usuario; }

    public void setUsuario(MUsuario usuario) { this.usuario = usuario; }

    @JsonIgnore
    public boolean tieneConexionGmail() {
        boolean renovable = refreshTokenCifrado != null && !refreshTokenCifrado.isBlank();
        boolean accesoVigente = accessTokenCifrado != null && !accessTokenCifrado.isBlank()
                && expiraEn != null && expiraEn.isAfter(Instant.now());
        return renovable || accesoVigente;
    }

    @JsonIgnore
    public boolean tieneConexionCalendar() {
        boolean renovable = refreshTokenCifrado != null && !refreshTokenCifrado.isBlank();
        boolean accesoVigente = accessTokenCifrado != null && !accessTokenCifrado.isBlank()
                && expiraEn != null && expiraEn.isAfter(Instant.now());
        return renovable || accesoVigente;
    }

    public String getAccessTokenCifrado() { return accessTokenCifrado; }
    public void setAccessTokenCifrado(String accessTokenCifrado) { this.accessTokenCifrado = accessTokenCifrado; }
    public String getRefreshTokenCifrado() { return refreshTokenCifrado; }
    public void setRefreshTokenCifrado(String refreshTokenCifrado) { this.refreshTokenCifrado = refreshTokenCifrado; }
    public Instant getExpiraEn() { return expiraEn; }
    public void setExpiraEn(Instant expiraEn) { this.expiraEn = expiraEn; }
    public String getGmailHistoryId() { return gmailHistoryId; }
    public void setGmailHistoryId(String gmailHistoryId) { this.gmailHistoryId = gmailHistoryId; }
    public Instant getGmailWatchExpiraEn() { return gmailWatchExpiraEn; }
    public void setGmailWatchExpiraEn(Instant gmailWatchExpiraEn) { this.gmailWatchExpiraEn = gmailWatchExpiraEn; }
    public Instant getGmailSincronizadoEn() { return gmailSincronizadoEn; }
    public void setGmailSincronizadoEn(Instant gmailSincronizadoEn) { this.gmailSincronizadoEn = gmailSincronizadoEn; }
    public boolean isGmailCargaInicialPendiente() { return gmailCargaInicialPendiente; }
    public void setGmailCargaInicialPendiente(boolean gmailCargaInicialPendiente) { this.gmailCargaInicialPendiente = gmailCargaInicialPendiente; }
    public String getGmailScopeConcedido() { return gmailScopeConcedido; }
    public void setGmailScopeConcedido(String gmailScopeConcedido) { this.gmailScopeConcedido = gmailScopeConcedido; }

    /** Indica si Google concedió el permiso ampliado (`gmail.modify`) al conectar la cuenta (RF-24). */
    @JsonIgnore
    public boolean tienePermisoModificarGmail() {
        return gmailScopeConcedido != null && gmailScopeConcedido.contains(ALCANCE_GMAIL_MODIFICAR);
    }
    public void desconectarGmail() {
        accessTokenCifrado = null;
        refreshTokenCifrado = null;
        expiraEn = null;
        gmailHistoryId = null;
        gmailWatchExpiraEn = null;
        gmailSincronizadoEn = null;
        gmailCargaInicialPendiente = false;
    }
}
