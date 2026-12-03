package com.luisda.fin_app_back.Repository;

import com.luisda.fin_app_back.Model.MCredencial;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;
import java.util.Optional;

/**
 * @uso               Persiste y consulta credenciales del administrador de contraseñas
 * @capa              Repositorio
 * @responsabilidades CRUD y búsquedas acotadas al usuario propietario
 * @datos             Recibe y devuelve entidades MCredencial
 * @dependencias      MCredencial, Spring Data JPA
 * @usadoPor          SCredencial
 */
public interface ICredencial extends JpaRepository<MCredencial, String> {

    List<MCredencial> findByUsuario_IdUsuarioOrderByRecursoAsc(String idUsuario);

    Optional<MCredencial> findByIdCredencialAndUsuario_IdUsuario(String idCredencial, String idUsuario);

    @Query("SELECT c FROM MCredencial c WHERE c.usuario.idUsuario = :idUsuario AND (" +
            "LOWER(c.nombre) LIKE LOWER(CONCAT('%', :termino, '%')) OR " +
            "LOWER(c.dominio) LIKE LOWER(CONCAT('%', :termino, '%')) OR " +
            "LOWER(c.ip) LIKE LOWER(CONCAT('%', :termino, '%')) OR " +
            "LOWER(c.recurso) LIKE LOWER(CONCAT('%', :termino, '%')) OR " +
            "LOWER(c.usuarioAcceso) LIKE LOWER(CONCAT('%', :termino, '%'))) " +
            "ORDER BY c.recurso ASC")
    List<MCredencial> buscarPropias(@Param("idUsuario") String idUsuario, @Param("termino") String termino);

    @Modifying
    @Query("DELETE FROM MCredencial c WHERE c.usuario.idUsuario = :idUsuario")
    int eliminarPorUsuario(@Param("idUsuario") String idUsuario);
}
