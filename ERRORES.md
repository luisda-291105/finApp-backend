# Catálogo de errores de autenticación

Generado por `python scripts/generate_errors.py`; la fuente es `ErrorCode`.

## Códigos públicos

| Código | HTTP | Mensaje |
|---|---:|---|
| `AUTH_INVALID_CREDENTIALS` | 401 | Credenciales incorrectas |
| `VALIDATION_ERROR` | 400 | Completa los campos |
| `AUTH_RATE_LIMITED` | 429 | Intenta más tarde |
| `AUTH_SESSION_EXPIRED` | 401 | Tu sesión ha expirado |
| `INTERNAL_ERROR` | 500 | Ocurrió un error inesperado |

## Motivos internos y código público asociado

Estos motivos solo se registran en logs; el cliente recibe el código público asociado.

| Motivo interno | Código público | HTTP |
|---|---|---:|
| `INVALID_PASSWORD` | `AUTH_INVALID_CREDENTIALS` | 401 |
| `USER_NOT_FOUND` | `AUTH_INVALID_CREDENTIALS` | 401 |
| `USER_INACTIVE` | `AUTH_INVALID_CREDENTIALS` | 401 |
| `AMBIGUOUS_USER` | `AUTH_INVALID_CREDENTIALS` | 401 |
| `IDENTIFIER_REQUIRED` | `VALIDATION_ERROR` | 400 |
| `PASSWORD_REQUIRED` | `VALIDATION_ERROR` | 400 |
| `IDENTIFIER_TOO_LONG` | `VALIDATION_ERROR` | 400 |
| `PASSWORD_TOO_LONG` | `VALIDATION_ERROR` | 400 |
| `LOCK_IDENTIFIER_IP` | `AUTH_RATE_LIMITED` | 429 |
| `LOCK_ACCOUNT` | `AUTH_RATE_LIMITED` | 429 |
| `LOCK_IP` | `AUTH_RATE_LIMITED` | 429 |
| `INACTIVITY` | `AUTH_SESSION_EXPIRED` | 401 |
| `ABSOLUTE_EXPIRATION` | `AUTH_SESSION_EXPIRED` | 401 |
| `REVOKED` | `AUTH_SESSION_EXPIRED` | 401 |
| `UNHANDLED_EXCEPTION` | `INTERNAL_ERROR` | 500 |
