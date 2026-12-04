"""Public interface for other modules that need authentication services.

Keep cross-module imports here; implementation modules remain private to auth.
"""

from app.modules.auth.errors import register_exception_handlers
from app.modules.auth.router import router, usuario_actual

__all__ = ["register_exception_handlers", "router", "usuario_actual"]
