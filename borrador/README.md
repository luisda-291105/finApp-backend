# Borrador

This folder is reserved for files that are fully superseded and safe to archive.

Audit of the auth migration through phase 5 found no replaced or deleted source files. The Spring modules remain part of the active backend, and the FastAPI modules are still imported by the application. No source files were moved here.

Before archiving a future file, remove its imports, build references, and runtime call sites first.
