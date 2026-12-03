package com.luisda.fin_app_back.Controller;

import com.luisda.fin_app_back.DTO.CredencialDTO;
import com.luisda.fin_app_back.DTO.CredencialSecretoDTO;
import com.luisda.fin_app_back.DTO.CredencialSolicitudDTO;
import com.luisda.fin_app_back.DTO.DuplicadoCredencialDTO;
import com.luisda.fin_app_back.DTO.RespuestaModalDTO;
import com.luisda.fin_app_back.Model.MCredencial;
import com.luisda.fin_app_back.Services.CredencialDuplicadaException;
import com.luisda.fin_app_back.Services.SAsistenteChat;
import com.luisda.fin_app_back.Services.SCredencial;
import com.luisda.fin_app_back.Services.SUsuarioActivo;
import com.luisda.fin_app_back.Services.SecretoNoRecuperableException;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.net.URI;
import java.util.List;
import java.util.Optional;

/**
 * Endpoints del administrador personal de contraseñas.
 * El secreto solo se entrega en la consulta explícita y nunca aparece en listados ni detalles.
 */
@RestController
@Tag(name = "Credenciales", description = "Administrador personal de contraseñas y claves.")
@RequestMapping("/credencial")
public class CCredencial {
    private final SCredencial credenciales;
    private final SAsistenteChat asistente;
    private final SUsuarioActivo usuarioActivo;

    public CCredencial(SCredencial credenciales, SAsistenteChat asistente, SUsuarioActivo usuarioActivo) {
        this.credenciales = credenciales;
        this.asistente = asistente;
        this.usuarioActivo = usuarioActivo;
    }

    @GetMapping
    @Operation(summary = "Listar credenciales", description = "Devuelve las credenciales del usuario autenticado sin contraseñas.")
    public ResponseEntity<?> listar(HttpServletRequest solicitud) {
        Optional<String> idUsuario = idUsuarioActivo(solicitud);
        if (idUsuario.isEmpty()) return noAutorizado();
        return ResponseEntity.ok(dtos(credenciales.listar(idUsuario.get())));
    }

    @GetMapping("/buscar")
    @Operation(summary = "Buscar credenciales", description = "Busca por identificador del recurso o usuario de acceso entre las credenciales propias.")
    public ResponseEntity<?> buscar(@RequestParam(name = "termino", required = false) String termino,
                                    HttpServletRequest solicitud) {
        Optional<String> idUsuario = idUsuarioActivo(solicitud);
        if (idUsuario.isEmpty()) return noAutorizado();
        return ResponseEntity.ok(dtos(credenciales.buscar(idUsuario.get(), termino)));
    }

    @GetMapping("/buscar-ia")
    @Operation(summary = "Buscar credenciales por sitio con IA",
            description = "Interpreta una consulta por dominio o sitio y devuelve solo las credenciales propias coincidentes. "
                    + "La IA solo recibe dominios; nunca usuarios de acceso ni contraseñas.")
    public ResponseEntity<?> buscarConIA(@RequestParam(name = "consulta", required = false) String consulta,
                                         HttpServletRequest solicitud) {
        Optional<String> idUsuario = idUsuarioActivo(solicitud);
        if (idUsuario.isEmpty()) return noAutorizado();
        if (consulta == null || consulta.isBlank()) {
            return ResponseEntity.badRequest()
                    .body(RespuestaModalDTO.error("Escribe qué sitio o dominio quieres buscar.", "credencial"));
        }
        return ResponseEntity.ok(dtos(asistente.buscarCredencialesPorSitio(idUsuario.get(), consulta)));
    }

    @GetMapping("/{idCredencial}")
    @Operation(summary = "Consultar credencial", description = "Devuelve los datos visibles de una credencial propia, sin la contraseña.")
    public ResponseEntity<?> detalle(@PathVariable String idCredencial, HttpServletRequest solicitud) {
        Optional<String> idUsuario = idUsuarioActivo(solicitud);
        if (idUsuario.isEmpty()) return noAutorizado();
        return credenciales.buscarPropia(idCredencial, idUsuario.get())
                .<ResponseEntity<?>>map(credencial -> ResponseEntity.ok(dto(credencial)))
                .orElseGet(this::noEncontrado);
    }

    @GetMapping("/{idCredencial}/contrasena")
    @Operation(summary = "Revelar contraseña",
            description = "Descifra la contraseña de una credencial propia. La respuesta no debe almacenarse en caché.")
    public ResponseEntity<?> revelar(@PathVariable String idCredencial, HttpServletRequest solicitud) {
        Optional<String> idUsuario = idUsuarioActivo(solicitud);
        if (idUsuario.isEmpty()) return noAutorizado();
        try {
            Optional<String> contrasena = credenciales.revelar(idCredencial, idUsuario.get());
            if (contrasena.isEmpty()) return noEncontrado();
            return ResponseEntity.ok()
                    .cacheControl(CacheControl.noStore())
                    .header(HttpHeaders.PRAGMA, "no-cache")
                    .header(HttpHeaders.EXPIRES, "0")
                    .body(new CredencialSecretoDTO(idCredencial, contrasena.get()));
        } catch (SecretoNoRecuperableException error) {
            return ResponseEntity.status(HttpStatus.INTERNAL_SERVER_ERROR)
                    .cacheControl(CacheControl.noStore())
                    .header(HttpHeaders.PRAGMA, "no-cache")
                    .body(RespuestaModalDTO.error("No se pudo recuperar la contraseña. Vuelve a guardarla.", null));
        }
    }

    @GetMapping("/{idCredencial}/imagen")
    @Operation(summary = "Consultar imagen", description = "Entrega la imagen asociada a una credencial propia sin exponer la contraseña.")
    public ResponseEntity<?> imagen(@PathVariable String idCredencial, HttpServletRequest solicitud) {
        Optional<String> idUsuario = idUsuarioActivo(solicitud);
        if (idUsuario.isEmpty()) return noAutorizado();
        Optional<MCredencial> propia = credenciales.buscarPropia(idCredencial, idUsuario.get());
        if (propia.isEmpty()) return noEncontrado();
        String imagen = propia.get().getImagen();
        if (imagen == null || imagen.isBlank()) return noEncontrado();
        if (imagen.regionMatches(true, 0, "data:", 0, 5)) {
            try {
                SCredencial.ImagenDataUri datos = SCredencial.decodificarDataUri(imagen);
                return ResponseEntity.ok()
                        .contentType(MediaType.parseMediaType(datos.tipo()))
                        .cacheControl(CacheControl.noCache().cachePrivate())
                        .body(datos.contenido());
            } catch (IllegalArgumentException error) {
                return noEncontrado();
            }
        }
        try {
            return ResponseEntity.status(HttpStatus.FOUND).location(URI.create(imagen)).build();
        } catch (IllegalArgumentException error) {
            return noEncontrado();
        }
    }

    @PostMapping
    @Operation(summary = "Crear credencial", description = "Crea una credencial asociada únicamente al usuario autenticado.")
    public ResponseEntity<?> crear(@RequestBody CredencialSolicitudDTO solicitudCredencial,
                                   @RequestParam(name = "confirmarDuplicado", defaultValue = "false")
                                   boolean confirmarDuplicado,
                                   HttpServletRequest solicitud) {
        Optional<String> idUsuario = idUsuarioActivo(solicitud);
        if (idUsuario.isEmpty()) return noAutorizado();
        try {
            MCredencial creada = credenciales.crear(idUsuario.get(), solicitudCredencial, confirmarDuplicado);
            return ResponseEntity.status(HttpStatus.CREATED).body(dto(creada));
        } catch (CredencialDuplicadaException error) {
            return ResponseEntity.status(HttpStatus.CONFLICT).body(duplicado(error));
        } catch (IllegalArgumentException error) {
            return ResponseEntity.badRequest().body(RespuestaModalDTO.error(error.getMessage(), "credencial"));
        } catch (IllegalStateException error) {
            return ResponseEntity.status(HttpStatus.INTERNAL_SERVER_ERROR)
                    .body(RespuestaModalDTO.error("No se pudo proteger la credencial.", null));
        }
    }

    @PutMapping("/{idCredencial}")
    @Operation(summary = "Editar credencial", description = "Actualiza una credencial propia. Sin nueva contraseña se conserva la anterior.")
    public ResponseEntity<?> actualizar(@PathVariable String idCredencial,
                                        @RequestBody CredencialSolicitudDTO solicitudCredencial,
                                        @RequestParam(name = "confirmarDuplicado", defaultValue = "false")
                                        boolean confirmarDuplicado,
                                        HttpServletRequest solicitud) {
        Optional<String> idUsuario = idUsuarioActivo(solicitud);
        if (idUsuario.isEmpty()) return noAutorizado();
        try {
            return ResponseEntity.ok(dto(credenciales.actualizar(
                    idCredencial, idUsuario.get(), solicitudCredencial, confirmarDuplicado)));
        } catch (CredencialDuplicadaException error) {
            return ResponseEntity.status(HttpStatus.CONFLICT).body(duplicado(error));
        } catch (IllegalArgumentException error) {
            return ResponseEntity.badRequest().body(RespuestaModalDTO.error(error.getMessage(), "credencial"));
        } catch (IllegalStateException error) {
            return noEncontrado();
        }
    }

    @DeleteMapping("/{idCredencial}")
    @Operation(summary = "Eliminar credencial", description = "Elimina una credencial propia y su secreto asociado.")
    public ResponseEntity<?> eliminar(@PathVariable String idCredencial, HttpServletRequest solicitud) {
        Optional<String> idUsuario = idUsuarioActivo(solicitud);
        if (idUsuario.isEmpty()) return noAutorizado();
        if (!credenciales.eliminar(idCredencial, idUsuario.get())) return noEncontrado();
        return ResponseEntity.ok(RespuestaModalDTO.exito("Credencial eliminada.", null));
    }

    private Optional<String> idUsuarioActivo(HttpServletRequest solicitud) {
        return usuarioActivo.obtenerIdUsuario(solicitud);
    }

    private List<CredencialDTO> dtos(List<MCredencial> lista) {
        return lista.stream().map(this::dto).toList();
    }

    private CredencialDTO dto(MCredencial credencial) {
        String nombre = credencial.getNombre();
        String dominio = credencial.getDominio();
        String ip = credencial.getIp();
        String recurso = credencial.getRecurso();
        // Compatibilidad con registros creados antes de separar nombre, dominio e IP.
        if (vacio(nombre) && vacio(dominio) && vacio(ip) && !vacio(recurso)) {
            nombre = recurso;
        }
        return new CredencialDTO(
                credencial.getIdCredencial(),
                credencial.getImagen(),
                recurso,
                nombre,
                dominio,
                ip,
                credencial.getUsuarioAcceso(),
                credencial.getFechaCreacion(),
                credencial.getFechaActualizacion());
    }

    private DuplicadoCredencialDTO duplicado(CredencialDuplicadaException error) {
        List<DuplicadoCredencialDTO.Coincidencia> coincidencias = error.getDuplicados().stream()
                .map(credencial -> new DuplicadoCredencialDTO.Coincidencia(
                        credencial.getIdCredencial(),
                        credencial.getNombre(),
                        credencial.getDominio(),
                        credencial.getIp(),
                        credencial.getUsuarioAcceso()))
                .toList();
        return new DuplicadoCredencialDTO(
                error.getCodigo(),
                error.getMessage(),
                error.getDiferencias(),
                coincidencias);
    }

    private boolean vacio(String valor) {
        return valor == null || valor.isBlank();
    }

    private ResponseEntity<RespuestaModalDTO> noAutorizado() {
        return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                .body(RespuestaModalDTO.error("Inicia sesión para consultar tus credenciales.", null));
    }

    private ResponseEntity<RespuestaModalDTO> noEncontrado() {
        return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(RespuestaModalDTO.error("No se encontró la credencial.", null));
    }
}
