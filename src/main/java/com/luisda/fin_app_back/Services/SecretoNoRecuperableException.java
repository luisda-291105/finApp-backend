package com.luisda.fin_app_back.Services;

/** Se lanza cuando el material cifrado de una credencial no puede descifrarse. */
public class SecretoNoRecuperableException extends RuntimeException {
    private static final long serialVersionUID = 1L;

    public SecretoNoRecuperableException(String mensaje, Throwable causa) {
        super(mensaje, causa);
    }
}
