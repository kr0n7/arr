"""Secretos en un TOML montado en el contenedor, nunca en la BBDD."""
import tomllib
from pathlib import Path
from typing import Any

from ecoarr.config import ajustes

_cache: dict[str, Any] | None = None


def cargar(recargar: bool = False) -> dict[str, Any]:
    global _cache
    if _cache is None or recargar:
        ruta = Path(ajustes().secretos)
        _cache = tomllib.loads(ruta.read_text("utf-8")) if ruta.is_file() else {}
    return _cache


def secreto(clave: str) -> Any:
    """`secreto("hdolimpo.token")` o `secreto("hdolimpo")` para la sección. KeyError si falta."""
    valor: Any = cargar()
    for parte in clave.split("."):
        if not isinstance(valor, dict) or parte not in valor:
            raise KeyError(f"secreto no definido: {clave}")
        valor = valor[parte]
    return valor


def existe(clave: str) -> bool:
    try:
        secreto(clave)
        return True
    except KeyError:
        return False
