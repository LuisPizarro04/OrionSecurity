"""Identificación de conflictos de unicidad en SQLite y PostgreSQL."""

def conflicto_unicidad(exc, nombre, columnas_sqlite=None):
    causa = exc.__cause__
    diag = getattr(causa, "diag", None)
    if diag is not None:
        return (
            getattr(causa, "sqlstate", getattr(causa, "pgcode", None)) == "23505"
            and getattr(diag, "constraint_name", None) == nombre
        )

    mensaje = str(causa or exc)
    if mensaje == f"UNIQUE constraint failed: index '{nombre}'":
        return True

    return bool(columnas_sqlite and mensaje ==
                f"UNIQUE constraint failed: {columnas_sqlite}")
