package com.luisda.fin_app_back.Services;

import com.luisda.fin_app_back.Model.MUsuario;
import com.luisda.fin_app_back.Repository.IUsuario;
import com.luisda.fin_app_back.Repository.IContacto;
import com.luisda.fin_app_back.Repository.IFuentes;
import com.luisda.fin_app_back.Repository.IGrupo;
import com.luisda.fin_app_back.Repository.ITarjeta;
import com.luisda.fin_app_back.Repository.IMuestraRepository;
import com.luisda.fin_app_back.Repository.ICredencial;
import com.luisda.fin_app_back.Model.MContacto;
import com.luisda.fin_app_back.Model.MCredencial;
import com.luisda.fin_app_back.Model.MFuente;
import com.luisda.fin_app_back.Model.MGrupo;
import com.luisda.fin_app_back.Model.MTarjeta;
import com.luisda.fin_app_back.Model.MMuestra;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.regex.Pattern;


/**
 * @uso               Gestiona las operaciones disponibles de usuarios
 * @capa              Servicio
 * @responsabilidades CRUD, búsquedas por contacto y nombre, y unicidad del contacto
 * @datos             Recibe y devuelve entidades MUsuario
 * @dependencias      UsuarioRepository, SValidadorOperaciones
 * @usadoPor          Capas consumidoras de servicios
 */
@Service
public  class SUsuario {
    private static final Pattern CORREO_VALIDO = Pattern.compile("^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$");
    private static final Pattern TELEFONO_VALIDO = Pattern.compile("^\\+?\\d{7,15}$");
    private final IUsuario IUsuario;
    private final SVerificadorContrasena verificador;
    private final IContacto contactos;
    private final IFuentes fuentes;
    private final IGrupo grupos;
    private final ITarjeta tarjetas;
    private final IMuestraRepository muestras;
    private final ICredencial credenciales;

    // Constructor
    @org.springframework.beans.factory.annotation.Autowired
    public SUsuario(IUsuario iUsuario, SVerificadorContrasena verificador, IContacto contactos,
                    IFuentes fuentes, IGrupo grupos, ITarjeta tarjetas,
                    IMuestraRepository muestras, ICredencial credenciales) {
        IUsuario = iUsuario;
        this.verificador = verificador;
        this.contactos = contactos;
        this.fuentes = fuentes;
        this.grupos = grupos;
        this.tarjetas = tarjetas;
        this.muestras = muestras;
        this.credenciales = credenciales;
    }

    /** Constructor de compatibilidad para pruebas que no ejercitan el ciclo de vida de credenciales. */
    public SUsuario(IUsuario iUsuario, SVerificadorContrasena verificador, IContacto contactos,
                    IFuentes fuentes, IGrupo grupos, ITarjeta tarjetas, IMuestraRepository muestras) {
        this(iUsuario, verificador, contactos, fuentes, grupos, tarjetas, muestras, null);
    }

    /** Indica si existe al menos una cuenta registrada (para distinguir el primer acceso). */
    public boolean hayUsuariosRegistrados() {
        return IUsuario.count() > 0;
    }

    /** Agrega un usuario  */
    public MUsuario crear(MUsuario MUsuario) throws Exception{
        if (MUsuario == null || MUsuario.getIdUsuario() == null || MUsuario.getIdUsuario().isBlank()) {
            throw new IllegalArgumentException("La identificación es obligatoria.");
        }
        String identificacion = MUsuario.getIdUsuario().trim();
        if (IUsuario.existsById(identificacion)) {
            throw new IllegalStateException("Ya existe un usuario con esta identificación.");
        }
        if (MUsuario.getContrasena() == null || MUsuario.getContrasena().length() < 8) {
            throw new IllegalArgumentException("La contraseña debe tener al menos 8 caracteres.");
        }
        String correo = normalizarCorreo(MUsuario.getCorreo());
        if (correo != null && !CORREO_VALIDO.matcher(correo).matches()) {
            throw new IllegalArgumentException("Ingresa un correo electrónico válido.");
        }
        if (correo != null && IUsuario.findByCorreoIgnoreCase(correo).isPresent()) {
            throw new IllegalStateException("Ya existe una cuenta con este correo.");
        }
        String telefono = normalizarTelefono(MUsuario.getTelefono());
        if (telefono != null && !TELEFONO_VALIDO.matcher(telefono).matches()) {
            throw new IllegalArgumentException("Ingresa un teléfono válido con al menos 7 dígitos.");
        }
        if (telefono != null && IUsuario.findByTelefono(telefono).isPresent()) {
            throw new IllegalStateException("Ya existe una cuenta con este teléfono.");
        }
        MUsuario.setIdUsuario(identificacion);
        MUsuario.setCorreo(correo);
        MUsuario.setTelefono(telefono);
        MUsuario.setFechaCreacion(java.time.LocalDate.now());
        MUsuario.setContrasena(verificador.codificar(MUsuario.getContrasena()));
        return IUsuario.save(MUsuario);
    }

    private String normalizarTelefono(String telefono) {
        if (telefono == null || telefono.isBlank()) return null;
        String limpio = telefono.trim();
        if (!limpio.matches("^[+\\d\\s().-]+$")) return limpio;
        return limpio.replaceAll("[\\s().-]", "");
    }

    private String normalizarCorreo(String correo) {
        if (correo == null || correo.isBlank()) return null;
        return correo.trim().toLowerCase(Locale.ROOT);
    }

    /** Consulta todos los usuarios. */
    public List<MUsuario> buscarTodos() throws Exception{
        try {
            return this.IUsuario.findAll();
        }catch (Exception error) {
            throw new Exception(error.getMessage());
        }
    }

    /** Consulta un usuario por nombre */
    public List<MUsuario> buscarPorNombre(String nombreUsuario) throws Exception{
        try {
            return this.IUsuario.buscarPorNombre(nombreUsuario);
        }catch (Exception error) {
            throw new Exception(error.getMessage());
        }
    }

    /** Consulta un usuario por identificador. */
    public Optional<MUsuario> buscarPorId(String idUsuario) throws Exception{
        try {
            return this.IUsuario.findById(idUsuario);
        }catch (Exception error) {
            throw new Exception(error.getMessage());
        }
    }

    /** Elimina el usuario identificado y sus credenciales propias. */
    @Transactional
    public Boolean eliminar(String idUsuario) throws Exception{
        try {
            Optional<MUsuario> usuarioEncontrado = this.IUsuario.findById(idUsuario);
            if (usuarioEncontrado.isPresent()){
                if (credenciales != null) credenciales.eliminarPorUsuario(idUsuario);
                this.IUsuario.deleteById(idUsuario);
                return true;
            }else {
                throw new Exception("No se puede eliminar porque usuario no registrado");
            }
        }catch (Exception error) {
            throw new Exception(error.getMessage());
        }
    }

    /** Actualiza un usuario existente y comprueba que exista */

    @Transactional
    public MUsuario modificar(MUsuario cambios , String idUsuario ) throws Exception{
            Optional<MUsuario> usuarioEncontrado = IUsuario.findById(idUsuario);
            if (usuarioEncontrado.isPresent()) {
                MUsuario anterior = usuarioEncontrado.get();
                String nuevoId = cambios.getIdUsuario() == null ? idUsuario : cambios.getIdUsuario().trim();
                if (!nuevoId.equals(idUsuario)) {
                    throw new IllegalArgumentException("El idUsuario es inmutable.");
                }
                if (cambios.getNombre() == null || cambios.getNombre().isBlank()) {
                    throw new IllegalArgumentException("El nombre es obligatorio.");
                }
                if (cambios.getContrasena() != null && !cambios.getContrasena().isBlank()
                        && cambios.getContrasena().length() < 8) {
                    throw new IllegalArgumentException("La contraseña debe tener al menos 8 caracteres.");
                }

                String correoNuevo = cambios.getCorreo() == null ? anterior.getCorreo() : normalizarCorreo(cambios.getCorreo());
                if (correoNuevo != null && !CORREO_VALIDO.matcher(correoNuevo).matches()) {
                    throw new IllegalArgumentException("Ingresa un correo electrónico válido.");
                }
                if (correoNuevo != null && !correoNuevo.equalsIgnoreCase(anterior.getCorreo())
                        && IUsuario.findByCorreoIgnoreCase(correoNuevo).isPresent()) {
                    throw new IllegalStateException("Ya existe una cuenta con este correo.");
                }

                String telefonoNuevo = cambios.getTelefono() == null ? anterior.getTelefono() : normalizarTelefono(cambios.getTelefono());
                if (telefonoNuevo != null && !TELEFONO_VALIDO.matcher(telefonoNuevo).matches()) {
                    throw new IllegalArgumentException("Ingresa un teléfono válido con al menos 7 dígitos.");
                }
                if (telefonoNuevo != null && !telefonoNuevo.equals(anterior.getTelefono())
                        && IUsuario.findByTelefono(telefonoNuevo).isPresent()) {
                    throw new IllegalStateException("Ya existe una cuenta con este teléfono.");
                }

                anterior.setNombre(cambios.getNombre().trim());
                if (cambios.getContrasena() != null && !cambios.getContrasena().isBlank()) {
                    anterior.setContrasena(verificador.codificar(cambios.getContrasena()));
                }
                anterior.setCorreo(correoNuevo);
                anterior.setTelefono(telefonoNuevo);
                return IUsuario.save(anterior);
            }
            throw new IllegalStateException("No se puede modificar porque el usuario no está registrado.");
    }
}
