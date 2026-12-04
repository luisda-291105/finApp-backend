"""Domain errors owned by usuarios."""


class UsuarioNoEncontrado(LookupError):
    pass


class IdentificadorDuplicado(Exception):
    def __init__(self, campo: str) -> None:
        self.campo = campo
        super().__init__(campo)


class UsuarioRegistroInvalido(Exception):
    def __init__(
        self,
        status_code: int,
        message: str,
        field: str | None = None,
        code: str | None = None,
        fields: list[str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.message = message
        self.field = field
        self.code = code
        self.fields = fields or ([field] if field else [])
        super().__init__(message)
