"""Generate ERRORES.md from the authentication error enum."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.modules.auth.errors import ErrorCode  # noqa: E402


def render_error_catalog() -> str:
    public_codes = [code for code in ErrorCode if not code.is_internal]
    internal_codes = [code for code in ErrorCode if code.is_internal]
    lines = [
        "# Catálogo de errores de autenticación",
        "",
        "Generado por `python scripts/generate_errors.py`; la fuente es `ErrorCode`.",
        "",
        "## Códigos públicos",
        "",
        "| Código | HTTP | Mensaje |",
        "|---|---:|---|",
    ]
    for code in public_codes:
        lines.append(f"| `{code.value}` | {code.http_status} | {code.public_message} |")
    lines.extend(
        [
            "",
            "## Motivos internos y código público asociado",
            "",
            "Estos motivos solo se registran en logs; "
            "el cliente recibe el código público asociado.",
            "",
            "| Motivo interno | Código público | HTTP |",
            "|---|---|---:|",
        ]
    )
    for code in internal_codes:
        public = code.public_definition
        lines.append(f"| `{code.value}` | `{public.value}` | {public.http_status} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--check", action="store_true", help="Falla si ERRORES.md está desactualizado."
    )
    args = parser.parse_args()
    destination = ROOT / "ERRORES.md"
    generated = render_error_catalog()
    if args.check:
        if not destination.exists() or destination.read_text(encoding="utf-8") != generated:
            print("ERRORES.md está desactualizado; ejecuta python scripts/generate_errors.py.")
            return 1
        return 0
    destination.write_text(generated, encoding="utf-8")
    print(f"Catálogo generado en {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
