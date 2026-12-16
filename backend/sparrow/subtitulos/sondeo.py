"""Qué idiomas de audio y subtítulos tiene ya un fichero (ffprobe + externos)."""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

# ISO 639-2 (lo que escribe ffprobe) -> 639-1
_ISO = {"spa": "es", "esp": "es", "es": "es", "eng": "en", "en": "en", "cat": "ca",
        "jpn": "ja", "fre": "fr", "fra": "fr", "ger": "de", "deu": "de", "ita": "it",
        "por": "pt", "glg": "gl", "baq": "eu", "eus": "eu"}
_LATINO = re.compile(r"(?i)latin|lat\b|419|m[eé]xic")
EXT_SUBS = {".srt", ".ass", ".ssa", ".sub", ".vtt"}


@dataclass
class Pista:
    idioma: str | None  # 'es', 'es-419', 'en'...
    forzado: bool = False
    titulo: str | None = None


@dataclass
class Sondeo:
    duracion_seg: float | None = None
    audio: list[Pista] = field(default_factory=list)
    subs_internos: list[Pista] = field(default_factory=list)
    subs_externos: list[Pista] = field(default_factory=list)


def _idioma(codigo: str | None, titulo: str | None) -> str | None:
    if not codigo or codigo == "und":
        return None
    base = _ISO.get(codigo.lower(), codigo.lower()[:2])
    if base == "es" and titulo and _LATINO.search(titulo):
        return "es-419"
    return base


def parsear_ffprobe(datos: dict) -> Sondeo:
    s = Sondeo()
    try:
        s.duracion_seg = float(datos.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        pass
    for st in datos.get("streams", []):
        tags = {k.lower(): v for k, v in (st.get("tags") or {}).items()}
        titulo = tags.get("title")
        pista = Pista(_idioma(tags.get("language"), titulo),
                      bool((st.get("disposition") or {}).get("forced")), titulo)
        if st.get("codec_type") == "audio":
            s.audio.append(pista)
        elif st.get("codec_type") == "subtitle":
            s.subs_internos.append(pista)
    return s


def subs_externos(video: Path) -> list[Pista]:
    """Video.es.srt, Video.spa.forced.srt, Video.srt (sin idioma)..."""
    res = []
    for p in video.parent.glob(video.stem + ".*"):
        if p.suffix.lower() not in EXT_SUBS:
            continue
        marcas = p.name[len(video.stem):-len(p.suffix)].lower().strip(".").split(".")
        marcas = [m for m in marcas if m]
        idioma = next((_idioma(m, None) for m in marcas if m in _ISO or m in ("es-419",)), None)
        if "es-419" in marcas:
            idioma = "es-419"
        res.append(Pista(idioma, "forced" in marcas or "forzado" in marcas))
    return res


async def sondear(video: Path, ffprobe: str = "ffprobe") -> Sondeo:
    proc = await asyncio.create_subprocess_exec(
        ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(video),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    salida, error = await proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe: {error.decode(errors='replace')[:300]}")
    s = parsear_ffprobe(json.loads(salida))
    s.subs_externos = subs_externos(video)
    return s


def necesita_subtitulos(s: Sondeo, idioma: str = "es") -> bool:
    """Regla del plan: sin audio ni subtítulos (no forzados) en español."""
    if any(p.idioma == idioma for p in s.audio):
        return False
    subs = s.subs_internos + s.subs_externos
    return not any(p.idioma == idioma and not p.forzado for p in subs)
