"""Secretos en un TOML montado en el contenedor, nunca en la BBDD."""
import tomllib
from pathlib import Path
from typing import Any

from sparrow.config import ajustes

_cache: dict[str, Any] | None = None
RUTA_ANTIGUA = Path("/run/secrets/ecoarr.toml")


class SecretoFaltante(KeyError):
    """Falta una clave en el TOML de secretos (la API responde 503)."""

    def __init__(self, clave: str):
        super().__init__(f"secreto no definido: {clave}")
        self.clave = clave


def cargar(recargar: bool = False) -> dict[str, Any]:
    global _cache
    if _cache is None or recargar:
        ruta = Path(ajustes().secretos)
        if not ruta.is_file() and RUTA_ANTIGUA.is_file():  # montaje de instalaciones anteriores
            ruta = RUTA_ANTIGUA
        _cache = tomllib.loads(ruta.read_text("utf-8")) if ruta.is_file() else {}
    return _cache


def secreto(clave: str) -> Any:
    """`secreto("hdolimpo.token")` o `secreto("hdolimpo")` para la sección. KeyError si falta."""
    valor: Any = cargar()
    for parte in clave.split("."):
        if not isinstance(valor, dict) or parte not in valor:
            raise SecretoFaltante(clave)
        valor = valor[parte]
    return valor


def existe(clave: str) -> bool:
    try:
        secreto(clave)
        return True
    except KeyError:
        return False
