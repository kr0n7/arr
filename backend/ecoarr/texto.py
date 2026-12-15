"""Normalización de títulos para búsqueda (sin tildes, minúsculas, sin puntuación).

El hilo de catálogo puede sustituirla por una más completa; mantener la firma `normalizar(str) -> str`.
"""
import re
import unicodedata

_NO_ALNUM = re.compile(r"[^0-9a-z]+")


def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto.casefold())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return _NO_ALNUM.sub(" ", t).strip()
