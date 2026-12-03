package com.luisda.fin_app_back.Services;

import com.luisda.fin_app_back.DTO.CredencialSolicitudDTO;
import com.luisda.fin_app_back.Model.MCredencial;
import com.luisda.fin_app_back.Model.MUsuario;
import com.luisda.fin_app_back.Repository.ICredencial;
import com.luisda.fin_app_back.Repository.IUsuario;
import org.springframework.stereotype.Service;

import java.net.URI;
import java.net.URISyntaxException;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * @uso               Gestiona el administrador personal de contraseñas y claves
 * @capa              Servicio
 * @responsabilidades CRUD acotado al propietario, búsqueda, cifrado del secreto y validación de la imagen
 * @datos             Metadatos visibles para el cliente; la contraseña solo se descifra en la consulta explícita
 * @dependencias      ICredencial, IUsuario, SAlmacenamientoCifrado
 * @usadoPor          CCredencial, SUsuario
 */
@Service
public class SCredencial {

    public static final int MAX_IMAGEN_BYTES = 2 * 1024 * 1024;
    public static final int MAX_RECURSO = 255;
    public static final int MAX_USUARIO = 255;
    public static final int MAX_CONTRASENA = 2048;
    public static final int MAX_CONTRASENA_BYTES = 3000;
    public static final int MAX_URL_IMAGEN = 2048;

    private static final Set<String> TIPOS_IMAGEN = Set.of("image/png", "image/jpeg", "image/gif", "image/webp");
    private static final Pattern DATA_URI = Pattern.compile(
            "^data:(image/(?:png|jpeg|gif|webp));base64,([A-Za-z0-9+/=\\r\\n]+)$",
            Pattern.CASE_INSENSITIVE | Pattern.DOTALL);

    /** Contenido binario de una imagen incrustada y su tipo MIME validado. */
    public record ImagenDataUri(String tipo, byte[] contenido) {
    }

    private final ICredencial credenciales;
    private final IUsuario usuarios;
    private final SAlmacenamientoCifrado cifrado;

    public SCredencial(ICredencial credenciales, IUsuario usuarios, SAlmacenamientoCifrado cifrado) {
        this.credenciales = credenciales;
        this.usuarios = usuarios;
        this.cifrado = cifrado;
    }

    /** Lista únicamente las credenciales del usuario, sin secretos. */
    public List<MCredencial> listar(String idUsuario) {
        return credenciales.findByUsuario_IdUsuarioOrderByRecursoAsc(idUsuario);
    }

    /** Busca por identificador del recurso o usuario de acceso solo entre las credenciales propias. */
    public List<MCredencial> buscar(String idUsuario, String termino) {
        if (termino == null || termino.isBlank()) return listar(idUsuario);
        String limpio = termino.trim();
        if (limpio.length() > MAX_RECURSO) limpio = limpio.substring(0, MAX_RECURSO);
        return credenciales.buscarPropias(idUsuario, limpio);
    }

    /** Devuelve una credencial solo si pertenece al usuario indicado. */
    public Optional<MCredencial> buscarPropia(String idCredencial, String idUsuario) {
        if (idCredencial == null || idCredencial.isBlank() || idUsuario == null || idUsuario.isBlank()) {
            return Optional.empty();
        }
        return credenciales.findByIdCredencialAndUsuario_IdUsuario(idCredencial.trim(), idUsuario);
    }

    public MCredencial crear(String idUsuario, CredencialSolicitudDTO solicitud) {
        return crear(idUsuario, solicitud, false);
    }

    public MCredencial crear(String idUsuario, CredencialSolicitudDTO solicitud, boolean confirmarDuplicado) {
        validarSolicitud(solicitud, true);
        MUsuario usuario = usuarios.findById(idUsuario)
                .orElseThrow(() -> new IllegalStateException("La sesión no corresponde a un usuario activo."));

        String nombre = normalizarIdentificador(solicitud.nombre());
        String dominio = normalizarIdentificador(solicitud.dominio());
        String ip = normalizarIdentificador(solicitud.ip());
        if (nombre.isEmpty() && solicitud.recurso() != null) {
            nombre = solicitud.recurso().trim();
        }
        validarIdentificadores(nombre, dominio, ip);

        String usuarioAcceso = normalizarOpcional(solicitud.usuario());
        String imagen = validarImagen(solicitud.imagen());
        String contrasena = contrasenaDeAlta(solicitud.contrasena());
        validarDuplicados(idUsuario, null, new DatosComparables(
                nombre, dominio, ip, usuarioAcceso, contrasena, imagen), confirmarDuplicado);

        MCredencial credencial = new MCredencial();
        credencial.setIdCredencial(UUID.randomUUID().toString());
        credencial.setUsuario(usuario);
        credencial.setNombre(nombre);
        credencial.setDominio(dominio);
        credencial.setIp(ip);
        credencial.setRecurso(recursoDerivado(nombre, dominio, ip));
        credencial.setUsuarioAcceso(usuarioAcceso);
        credencial.setImagen(imagen);
        credencial.setSecretoCifrado(cifrar(contrasena));
        LocalDateTime ahora = LocalDateTime.now();
        credencial.setFechaCreacion(ahora);
        credencial.setFechaActualizacion(ahora);
        return credenciales.save(credencial);
    }

    public MCredencial actualizar(String idCredencial, String idUsuario, CredencialSolicitudDTO solicitud) {
        return actualizar(idCredencial, idUsuario, solicitud, false);
    }

    public MCredencial actualizar(String idCredencial, String idUsuario, CredencialSolicitudDTO solicitud,
                                  boolean confirmarDuplicado) {
        validarSolicitud(solicitud, false);
        MCredencial existente = buscarPropia(idCredencial, idUsuario)
                .orElseThrow(() -> new IllegalStateException("No se encontró la credencial."));

        String nombre = normalizarIdentificador(existente.getNombre());
        String dominio = normalizarIdentificador(existente.getDominio());
        String ip = normalizarIdentificador(existente.getIp());
        // Compatibilidad: los registros antiguos solo tienen el campo recurso.
        if (nombre.isEmpty() && dominio.isEmpty() && ip.isEmpty()) {
            nombre = normalizarIdentificador(existente.getRecurso());
        }
        if (solicitud.nombre() != null) {
            nombre = solicitud.nombre().trim();
        } else if (solicitud.recurso() != null) {
            nombre = solicitud.recurso().trim();
        }
        if (solicitud.dominio() != null) dominio = solicitud.dominio().trim();
        if (solicitud.ip() != null) ip = solicitud.ip().trim();
        validarIdentificadores(nombre, dominio, ip);

        if (solicitud.contrasena() != null && solicitud.contrasena().isEmpty()) {
            throw new IllegalArgumentException("La contraseña no puede quedar vacía en una edición.");
        }
        String usuarioAcceso = solicitud.usuario() != null
                ? normalizarOpcional(solicitud.usuario())
                : existente.getUsuarioAcceso();
        String imagen = solicitud.imagen() != null ? validarImagen(solicitud.imagen()) : existente.getImagen();
        String contrasena = solicitud.contrasena() != null
                ? solicitud.contrasena()
                : descifrarParaComparar(existente.getSecretoCifrado());
        validarDuplicados(idUsuario, idCredencial, new DatosComparables(
                nombre, dominio, ip, usuarioAcceso, contrasena, imagen), confirmarDuplicado);

        existente.setNombre(nombre);
        existente.setDominio(dominio);
        existente.setIp(ip);
        existente.setRecurso(recursoDerivado(nombre, dominio, ip));
        existente.setUsuarioAcceso(usuarioAcceso);
        existente.setImagen(imagen);
        if (solicitud.contrasena() != null) existente.setSecretoCifrado(cifrar(contrasena));
        existente.setFechaActualizacion(LocalDateTime.now());
        return credenciales.save(existente);
    }

    public boolean eliminar(String idCredencial, String idUsuario) {
        Optional<MCredencial> existente = buscarPropia(idCredencial, idUsuario);
        if (existente.isEmpty()) return false;
        credenciales.delete(existente.get());
        return true;
    }

    /**
     * Descifra la contraseña de una credencial propia. Devuelve vacío cuando la credencial no existe
     * o pertenece a otro usuario.
     */
    public Optional<String> revelar(String idCredencial, String idUsuario) {
        Optional<MCredencial> propia = buscarPropia(idCredencial, idUsuario);
        if (propia.isEmpty()) return Optional.empty();
        String material = propia.get().getSecretoCifrado();
        if (material == null || material.isBlank()) return Optional.of("");
        try {
            return Optional.of(cifrado.descifrar(material));
        } catch (GeneralSecurityException | IllegalArgumentException error) {
            throw new SecretoNoRecuperableException(
                    "No se pudo recuperar la contraseña de la credencial.", error);
        }
    }

    /** Verifica si el valor es una URL http(s) o un data URI admitido. */
    public static boolean esImagenValida(String imagen) {
        try {
            validarImagen(imagen);
            return true;
        } catch (IllegalArgumentException error) {
            return false;
        }
    }

    /** Decodifica una imagen incrustada (data URI) ya validada. */
    public static ImagenDataUri decodificarDataUri(String imagen) {
        Matcher matcher = DATA_URI.matcher(imagen == null ? "" : imagen.trim());
        if (!matcher.matches()) {
            throw new IllegalArgumentException("La imagen no es un data URI admitido.");
        }
        String tipo = matcher.group(1).toLowerCase(Locale.ROOT);
        byte[] contenido;
        try {
            contenido = Base64.getDecoder().decode(matcher.group(2).replaceAll("\\s", ""));
        } catch (IllegalArgumentException error) {
            throw new IllegalArgumentException("La imagen no contiene datos Base64 válidos.");
        }
        if (contenido.length == 0 || contenido.length > MAX_IMAGEN_BYTES) {
            throw new IllegalArgumentException("La imagen supera el tamaño máximo permitido (2 MB).");
        }
        if (!coincideFormato(tipo, contenido)) {
            throw new IllegalArgumentException("El contenido de la imagen no coincide con su tipo declarado.");
        }
        return new ImagenDataUri(tipo, contenido);
    }

    /**
     * Valida la imagen recibida.
     *
     * @return el valor normalizado que debe persistirse ({@code null} si no hay imagen).
     */
    private static String validarImagen(String imagen) {
        if (imagen == null) return null;
        String valor = imagen.trim();
        if (valor.isEmpty()) return null;
        if (valor.regionMatches(true, 0, "data:", 0, 5)) {
            // 2 MB binarios ocupan unos 2,8 MB en Base64; se rechaza antes de decodificar.
            if (valor.length() > 3_000_000) {
                throw new IllegalArgumentException("La imagen supera el tamaño máximo permitido (2 MB).");
            }
            decodificarDataUri(valor);
            return valor;
        }
        if (valor.length() > MAX_URL_IMAGEN) {
            throw new IllegalArgumentException("La URL de la imagen no puede superar 2048 caracteres.");
        }
        try {
            URI uri = new URI(valor);
            String esquema = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase(Locale.ROOT);
            if (!("http".equals(esquema) || "https".equals(esquema)) || uri.getHost() == null) {
                throw new IllegalArgumentException("La imagen debe ser una URL http(s) o un data URI de imagen.");
            }
        } catch (URISyntaxException error) {
            throw new IllegalArgumentException("La URL de la imagen no es válida.");
        }
        return valor;
    }

    private static boolean coincideFormato(String tipo, byte[] contenido) {
        return switch (tipo) {
            case "image/png" -> contenido.length >= 8
                    && (contenido[0] & 0xFF) == 0x89 && contenido[1] == 'P' && contenido[2] == 'N' && contenido[3] == 'G'
                    && contenido[4] == 0x0D && contenido[5] == 0x0A && contenido[6] == 0x1A && contenido[7] == 0x0A;
            case "image/jpeg" -> contenido.length >= 3
                    && (contenido[0] & 0xFF) == 0xFF && (contenido[1] & 0xFF) == 0xD8 && (contenido[2] & 0xFF) == 0xFF;
            case "image/gif" -> contenido.length >= 6
                    && new String(contenido, 0, 6, StandardCharsets.US_ASCII).matches("GIF8[79]a");
            case "image/webp" -> contenido.length >= 12
                    && new String(contenido, 0, 4, StandardCharsets.US_ASCII).equals("RIFF")
                    && new String(contenido, 8, 4, StandardCharsets.US_ASCII).equals("WEBP");
            default -> false;
        };
    }

    private void validarSolicitud(CredencialSolicitudDTO solicitud, boolean esAlta) {
        if (solicitud == null) throw new IllegalArgumentException("Faltan los datos de la credencial.");
        validarLongitud(solicitud.nombre(), MAX_RECURSO, "El nombre del recurso no puede superar 255 caracteres.");
        validarLongitud(solicitud.dominio(), MAX_RECURSO, "El dominio no puede superar 255 caracteres.");
        validarLongitud(solicitud.ip(), 45, "La dirección IP no puede superar 45 caracteres.");
        validarLongitud(solicitud.recurso(), MAX_RECURSO,
                "El identificador del recurso no puede superar 255 caracteres.");
        if (solicitud.usuario() != null && solicitud.usuario().trim().length() > MAX_USUARIO) {
            throw new IllegalArgumentException("El usuario de acceso no puede superar 255 caracteres.");
        }
        if (solicitud.contrasena() != null
                && (solicitud.contrasena().length() > MAX_CONTRASENA
                || solicitud.contrasena().getBytes(StandardCharsets.UTF_8).length > MAX_CONTRASENA_BYTES)) {
            throw new IllegalArgumentException("La contraseña no puede superar 2048 caracteres.");
        }
        if (!esAlta && solicitud.contrasena() != null && solicitud.contrasena().isEmpty()) {
            throw new IllegalArgumentException("La contraseña no puede quedar vacía en una edición.");
        }
        if (solicitud.imagen() != null) validarImagen(solicitud.imagen());
    }

    private void validarIdentificadores(String nombre, String dominio, String ip) {
        if (nombre.isEmpty() && dominio.isEmpty() && ip.isEmpty()) {
            throw new IllegalArgumentException(
                    "Indica al menos el nombre, el dominio o la dirección IP del recurso.");
        }
        if (nombre.length() > MAX_RECURSO) {
            throw new IllegalArgumentException("El nombre del recurso no puede superar 255 caracteres.");
        }
        if (dominio.length() > MAX_RECURSO) {
            throw new IllegalArgumentException("El dominio no puede superar 255 caracteres.");
        }
        if (ip.length() > 45) {
            throw new IllegalArgumentException("La dirección IP no puede superar 45 caracteres.");
        }
    }

    /** Valores normalizados para comparar dos credenciales y detectar duplicados. */
    private record DatosComparables(String nombre, String dominio, String ip, String usuario,
                                    String contrasena, String imagen) {
    }

    /**
     * Regla de duplicados: 0 diferencias bloquea, 1 diferencia pide confirmación y 2 o más guarda.
     * Solo compara credenciales del mismo usuario y excluye la que se está editando.
     */
    private void validarDuplicados(String idUsuario, String idExcluir, DatosComparables nueva, boolean confirmar) {
        List<MCredencial> propias = credenciales.findByUsuario_IdUsuarioOrderByRecursoAsc(idUsuario);
        List<MCredencial> exactas = new ArrayList<>();
        List<MCredencial> similares = new ArrayList<>();
        List<String> diferenciasSimilares = new ArrayList<>();
        for (MCredencial candidata : propias) {
            if (idExcluir != null && idExcluir.equals(candidata.getIdCredencial())) continue;
            List<String> diferencias = diferencias(nueva, datosDe(candidata));
            if (diferencias.isEmpty()) {
                exactas.add(candidata);
            } else if (diferencias.size() == 1) {
                similares.add(candidata);
                if (!diferenciasSimilares.contains(diferencias.get(0))) {
                    diferenciasSimilares.add(diferencias.get(0));
                }
            }
        }
        if (!exactas.isEmpty()) {
            throw new CredencialDuplicadaException("DUPLICADO_EXACTO",
                    "Ya existe una credencial con los mismos datos. No se guardó para evitar duplicados.",
                    List.of(), exactas);
        }
        if (!similares.isEmpty() && !confirmar) {
            throw new CredencialDuplicadaException("CASI_DUPLICADO",
                    "Ya existe una credencial con los mismos datos excepto: "
                            + String.join(", ", diferenciasSimilares)
                            + ". Confirma si deseas guardarla igualmente.",
                    diferenciasSimilares, similares);
        }
    }

    private DatosComparables datosDe(MCredencial credencial) {
        return new DatosComparables(
                credencial.getNombre(),
                credencial.getDominio(),
                credencial.getIp(),
                credencial.getUsuarioAcceso(),
                descifrarParaComparar(credencial.getSecretoCifrado()),
                credencial.getImagen());
    }

    private List<String> diferencias(DatosComparables nueva, DatosComparables existente) {
        List<String> diferencias = new ArrayList<>();
        if (!normalizarComparacion(nueva.nombre()).equals(normalizarComparacion(existente.nombre()))) {
            diferencias.add("nombre");
        }
        if (!normalizarDominioComparacion(nueva.dominio())
                .equals(normalizarDominioComparacion(existente.dominio()))) {
            diferencias.add("dominio");
        }
        if (!normalizarComparacion(nueva.ip()).equals(normalizarComparacion(existente.ip()))) {
            diferencias.add("IP");
        }
        if (!normalizarComparacion(nueva.usuario()).equals(normalizarComparacion(existente.usuario()))) {
            diferencias.add("usuario");
        }
        if (!mismaContrasena(nueva.contrasena(), existente.contrasena())) {
            diferencias.add("contraseña");
        }
        if (!normalizarImagen(nueva.imagen()).equals(normalizarImagen(existente.imagen()))) {
            diferencias.add("imagen");
        }
        return diferencias;
    }

    private static boolean mismaContrasena(String nueva, String existente) {
        return nueva != null && existente != null && nueva.equals(existente);
    }

    private static String normalizarComparacion(String valor) {
        return valor == null ? "" : valor.trim().replaceAll("\\s+", " ").toLowerCase(Locale.ROOT);
    }

    private static String normalizarImagen(String valor) {
        // La URL y el Base64 distinguen mayúsculas: solo se ignora el espacio exterior.
        return valor == null ? "" : valor.trim();
    }

    private static String normalizarDominioComparacion(String valor) {
        String limpio = normalizarComparacion(valor);
        if (limpio.isEmpty()) return "";
        String conEsquema = limpio.startsWith("//")
                ? "https:" + limpio
                : limpio.matches("^[a-z][a-z0-9+.-]*://.*") ? limpio : "https://" + limpio;
        String host;
        try {
            host = new URI(conEsquema).getHost();
        } catch (URISyntaxException error) {
            host = null;
        }
        if (host == null || host.isBlank()) host = limpio;
        host = host.toLowerCase(Locale.ROOT);
        while (host.startsWith("www.")) host = host.substring(4);
        if (host.endsWith(".")) host = host.substring(0, host.length() - 1);
        return host;
    }

    private String descifrarParaComparar(String material) {
        if (material == null || material.isBlank()) return "";
        try {
            return cifrado.descifrar(material);
        } catch (GeneralSecurityException | IllegalArgumentException error) {
            // Si no se puede descifrar no se puede afirmar que sea la misma contraseña.
            return null;
        }
    }

    private static String recursoDerivado(String nombre, String dominio, String ip) {
        if (!nombre.isEmpty()) return nombre;
        if (!dominio.isEmpty()) return dominio;
        return ip;
    }

    private static String normalizarIdentificador(String valor) {
        return valor == null ? "" : valor.trim();
    }

    private void validarLongitud(String valor, int maximo, String mensaje) {
        if (valor != null && valor.trim().length() > maximo) {
            throw new IllegalArgumentException(mensaje);
        }
    }

    private String contrasenaDeAlta(String contrasena) {
        return contrasena == null ? "" : contrasena;
    }

    private String normalizarOpcional(String valor) {
        return valor == null ? "" : valor.trim();
    }

    private String cifrar(String valor) {
        try {
            return cifrado.cifrar(valor);
        } catch (GeneralSecurityException error) {
            throw new IllegalStateException("No se pudo proteger la contraseña de la credencial.", error);
        }
    }
}
