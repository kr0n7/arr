"""Utilidades de parseo comunes a los adaptadores."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urljoin, urlparse

_UNIDADES = {
    "b": 1, "kb": 1024, "kib": 1024, "mb": 1024**2, "mib": 1024**2,
    "gb": 1024**3, "gib": 1024**3, "tb": 1024**4, "tib": 1024**4,
}


def parse_tamano(texto: str | None) -> int | None:
    """'1,37 GB' / '1.37 GiB' / '734.2 MB' / '1.024,5 MB' -> bytes."""
    if not texto:
        return None
    m = re.search(r"([\d.,]+)\s*([kmgt]?i?b)\b", texto.strip(), re.I)
    if not m:
        return None
    num, unidad = m.group(1), m.group(2).lower()
    if "," in num and "." in num:
        # el último separador es el decimal
        if num.rfind(",") > num.rfind("."):
            num = num.replace(".", "").replace(",", ".")
        else:
            num = num.replace(",", "")
    else:
        num = num.replace(",", ".")
    try:
        return int(float(num) * _UNIDADES[unidad])
    except (ValueError, KeyError):
        return None


def parse_entero(texto: str | None) -> int | None:
    if texto is None:
        return None
    m = re.search(r"\d[\d.,]*", str(texto))
    if not m:
        return None
    return int(re.sub(r"[.,]", "", m.group(0)))


def parse_hace(texto: str, ahora: datetime | None = None) -> datetime | None:
    """'hace 3 horas', '2 days ago', '5 min' -> fecha UTC (filtro timeago)."""
    ahora = ahora or datetime.now(timezone.utc)
    t = texto.lower()
    if re.search(r"\b(ahora|now|just)\b", t):
        return ahora
    total = timedelta(0)
    patrones = {
        # (?![a-z]) en vez de \b: UnionFansub escribe "4h57m" (sin separador)
        r"(\d+)\s*(seg|sec|s(?![a-z]))": "seconds", r"(\d+)\s*(min|m(?![a-z]))": "minutes",
        r"(\d+)\s*(hora|hour|h(?![a-z]))": "hours", r"(\d+)\s*(d[ií]a|day|d(?![a-z]))": "days",
        r"(\d+)\s*(semana|week|w(?![a-z]))": "weeks",
    }
    hallado = False
    for patron, campo in patrones.items():
        for m in re.finditer(patron, t):
            total += timedelta(**{campo: int(m.group(1))})
            hallado = True
    for patron, dias in ((r"(\d+)\s*(mes|month)", 30), (r"(\d+)\s*(año|ano|year)", 365)):
        for m in re.finditer(patron, t):
            total += timedelta(days=int(m.group(1)) * dias)
            hallado = True
    if not hallado:
        if "ayer" in t or "yesterday" in t:
            return ahora - timedelta(days=1)
        return None
    return ahora - total


def parametro(url: str, nombre: str) -> str | None:
    vals = parse_qs(urlparse(url).query).get(nombre)
    return vals[0] if vals else None


def absoluta(base: str, ruta: str) -> str:
    return urljoin(base if base.endswith("/") else base + "/", ruta)


def texto_limpio(t: str | None) -> str:
    return re.sub(r"\s+", " ", t or "").strip()
