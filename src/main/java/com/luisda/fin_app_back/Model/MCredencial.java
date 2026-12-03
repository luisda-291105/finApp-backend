package com.luisda.fin_app_back.Model;

import com.fasterxml.jackson.annotation.JsonIgnore;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.Index;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.Lob;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import org.hibernate.annotations.OnDelete;
import org.hibernate.annotations.OnDeleteAction;

import java.time.LocalDateTime;

/**
 * @uso               Representa una credencial guardada en el administrador de contraseñas
 * @capa              Modelo
 * @responsabilidades Mantener los datos visibles y el secreto cifrado de una credencial propia
 * @datos             Identificador, imagen, recurso, usuario de acceso, secreto cifrado y fechas
 * @dependencias      JPA
 * @usadoPor          ICredencial, SCredencial
 */
@Entity
@Table(name = "credencial", indexes = {
        @Index(name = "idx_credencial_usuario", columnList = "id_usuario"),
        @Index(name = "idx_credencial_usuario_recurso", columnList = "id_usuario, recurso"),
        @Index(name = "idx_credencial_usuario_nombre", columnList = "id_usuario, nombre")
})
public class MCredencial {

    @Id
    @Column(name = "id_credencial", length = 36, nullable = false)
    private String idCredencial;

    /** Imagen opcional: URL http(s) o imagen incrustada como data URI. */
    @Lob
    @Column(name = "imagen", columnDefinition = "LONGTEXT")
    private String imagen;

    /** Nombre visible del recurso. */
    @Column(name = "nombre", length = 255)
    private String nombre;

    /** Nombre de dominio (DNS) asociado al recurso. */
    @Column(name = "dominio", length = 255)
    private String dominio;

    /** Dirección IP asociada al recurso. */
    @Column(name = "ip", length = 45)
    private String ip;

    /**
     * Identificador principal heredado y valor derivado para ordenar y mostrar.
     * Se calcula a partir de nombre, dominio o IP y se conserva por compatibilidad.
     */
    @Column(name = "recurso", length = 255, nullable = false)
    private String recurso;

    @Column(name = "usuario_acceso", length = 255, nullable = false)
    private String usuarioAcceso;

    /** Contraseña o clave cifrada con AES/GCM. Nunca se persiste en texto plano. */
    @Column(name = "secreto_cifrado", length = 4096, nullable = false)
    private String secretoCifrado;

    @Column(name = "fecha_creacion", nullable = false)
    private LocalDateTime fechaCreacion;

    @Column(name = "fecha_actualizacion", nullable = false)
    private LocalDateTime fechaActualizacion;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "id_usuario", nullable = false)
    @OnDelete(action = OnDeleteAction.CASCADE)
    private MUsuario usuario;

    public MCredencial() {
    }

    public String getIdCredencial() {
        return idCredencial;
    }

    public void setIdCredencial(String idCredencial) {
        this.idCredencial = idCredencial;
    }

    public String getImagen() {
        return imagen;
    }

    public void setImagen(String imagen) {
        this.imagen = imagen;
    }

    public String getNombre() {
        return nombre;
    }

    public void setNombre(String nombre) {
        this.nombre = nombre;
    }

    public String getDominio() {
        return dominio;
    }

    public void setDominio(String dominio) {
        this.dominio = dominio;
    }

    public String getIp() {
        return ip;
    }

    public void setIp(String ip) {
        this.ip = ip;
    }

    public String getRecurso() {
        return recurso;
    }

    public void setRecurso(String recurso) {
        this.recurso = recurso;
    }

    public String getUsuarioAcceso() {
        return usuarioAcceso;
    }

    public void setUsuarioAcceso(String usuarioAcceso) {
        this.usuarioAcceso = usuarioAcceso;
    }

    @JsonIgnore
    public String getSecretoCifrado() {
        return secretoCifrado;
    }

    public void setSecretoCifrado(String secretoCifrado) {
        this.secretoCifrado = secretoCifrado;
    }

    public LocalDateTime getFechaCreacion() {
        return fechaCreacion;
    }

    public void setFechaCreacion(LocalDateTime fechaCreacion) {
        this.fechaCreacion = fechaCreacion;
    }

    public LocalDateTime getFechaActualizacion() {
        return fechaActualizacion;
    }

    public void setFechaActualizacion(LocalDateTime fechaActualizacion) {
        this.fechaActualizacion = fechaActualizacion;
    }

    @JsonIgnore
    public MUsuario getUsuario() {
        return usuario;
    }

    public void setUsuario(MUsuario usuario) {
        this.usuario = usuario;
    }
}
