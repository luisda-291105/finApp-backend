package com.luisda.fin_app_back.Services;

import com.luisda.fin_app_back.Model.MCredencial;

import java.util.List;

/**
 * @uso               Señala una credencial duplicada o casi duplicada antes de guardarla
 * @capa              Servicio
 * @responsabilidades Transportar el código, los campos que difieren y las credenciales existentes
 * @datos             Código DUPLICADO_EXACTO / CASI_DUPLICADO, diferencias y coincidencias
 * @dependencias      MCredencial
 * @usadoPor          SCredencial, CCredencial
 */
public class CredencialDuplicadaException extends RuntimeException {

    private final String codigo;
    private final List<String> diferencias;
    private final List<MCredencial> duplicados;

    public CredencialDuplicadaException(String codigo, String mensaje,
                                        List<String> diferencias, List<MCredencial> duplicados) {
        super(mensaje);
        this.codigo = codigo;
        this.diferencias = List.copyOf(diferencias);
        this.duplicados = List.copyOf(duplicados);
    }

    public String getCodigo() {
        return codigo;
    }

    public List<String> getDiferencias() {
        return diferencias;
    }

    public List<MCredencial> getDuplicados() {
        return duplicados;
    }
}
