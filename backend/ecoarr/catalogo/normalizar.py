"""Normalización de títulos para comparar en español.

Objetivo: que «El Señor de los Anillos: La Comunidad del Anillo»,
«el senor de los anillos la comunidad del anillo» y
«Senor.De.Los.Anillos.La.Comunidad.Del.Anillo» den la misma clave.
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

# Artículos iniciales que se quitan para comparar (es, en, ca, fr, it).
ARTICULOS = {
    "el", "la", "los", "las", "lo", "un", "una", "unos", "unas",
    "the", "a", "an", "els", "les", "le", "l", "il", "gli",
}

_ROMANOS = {
    "ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6",
    "vii": "7", "viii": "8", "ix": "9", "x": "10",
}

_NO_ALFANUM = re.compile(r"[^0-9a-z]+")
_ESPACIOS = re.compile(r"\s+")


def quitar_tildes(texto: str) -> str:
    """Quita diacríticos (á→a, ñ→n, ç→c, ü→u)."""
    descompuesto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in descompuesto if not unicodedata.combining(c))


def normalizar(titulo: str, quitar_articulo: bool = True) -> str:
    """Clave de comparación: minúsculas, sin tildes ni puntuación,
    romanos a números y sin artículo inicial."""
    if not titulo:
        return ""
    t = quitar_tildes(titulo).lower()
    t = t.replace("&", " y ").replace("'", "")
    t = _NO_ALFANUM.sub(" ", t)
    palabras = [_ROMANOS.get(p, p) for p in t.split()]
    if quitar_articulo and len(palabras) > 1 and palabras[0] in ARTICULOS:
        palabras = palabras[1:]
    return " ".join(palabras)


def limpiar_espacios(texto: str) -> str:
    return _ESPACIOS.sub(" ", texto).strip()


def similitud(a: str, b: str) -> float:
    """Similitud 0..1 entre dos títulos ya normalizados.

    Combina ratio de secuencia y solapamiento de palabras para tolerar
    subtítulos añadidos («Dune» vs «Dune Parte Dos» no debe dar 1.0, pero
    «Senor Anillos Comunidad Anillo» vs su versión con artículos sí alto).
    """
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ratio = SequenceMatcher(None, a, b).ratio()
    pa, pb = set(a.split()), set(b.split())
    jaccard = len(pa & pb) / len(pa | pb)
    return round(max(ratio, jaccard) * 0.7 + min(ratio, jaccard) * 0.3, 4)
