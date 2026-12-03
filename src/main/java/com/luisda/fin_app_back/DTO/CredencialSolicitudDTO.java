package com.luisda.fin_app_back.DTO;

/**
 * Datos editables de una credencial.
 *
 * <p>El identificador del recurso se separa en {@code nombre}, {@code dominio} e {@code ip}.
 * Al menos uno de los tres debe quedar informado. {@code recurso} se acepta como alias heredado:
 * si no se envía {@code nombre}, su valor se usa como nombre visible.</p>
 *
 * <ul>
 *   <li>{@code imagen}: {@code null} conserva la imagen actual en una edición; {@code ""} la retira.</li>
 *   <li>{@code usuario}: {@code null} conserva el usuario de acceso en una edición; {@code ""} lo vacía.</li>
 *   <li>{@code contrasena}: {@code null} conserva la existente en una edición; una cadena vacía se rechaza.</li>
 * </ul>
 */
public record CredencialSolicitudDTO(
        String imagen,
        String recurso,
        String nombre,
        String dominio,
        String ip,
        String usuario,
        String contrasena) {

    /** Constructor de compatibilidad con clientes que aún envían un único identificador. */
    public CredencialSolicitudDTO(String imagen, String recurso, String usuario, String contrasena) {
        this(imagen, recurso, null, null, null, usuario, contrasena);
    }
}
