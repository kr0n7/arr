from sqlalchemy import CheckConstraint


def check_en(columna: str, valores: tuple[str, ...], nombre: str | None = None) -> CheckConstraint:
    lista = ", ".join(f"'{v}'" for v in valores)
    return CheckConstraint(f"{columna} IN ({lista})", name=nombre or columna)
