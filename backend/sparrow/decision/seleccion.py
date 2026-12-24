"""Selección de release con las reglas del plan (§6).

El parseo del nombre lo hace sparrow.catalogo.parser (hilo de catálogo):
`parsear_release(nombre) -> ReleaseInfo` y `emparejar(release, obra) -> float`.
Aquí solo se usa la vista `InfoRelease`, que se construye con `info_desde()`
leyendo atributos de ReleaseInfo de forma tolerante.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Iterable

from sparrow.indexadores.modelos import ReleaseIndexador

FUENTES_PROHIBIDAS = {"cam", "ts", "telesync", "telecine", "tc", "workprint", "brdisk"}
PUNTOS_FUENTE = {
    "bdremux": 15, "remux": 15, "bluray": 12, "webdl": 10, "microhd": 8,
    "webrip": 6, "hdtv": 4, "dvdrip": 2, "dvd": 2,
}
PUNTOS_RESOLUCION = {2160: 25, 1080: 30, 720: 20, 576: 6, 480: 5}
UMBRAL_EMPAREJAMIENTO = 0.85  # el mismo que sparrow.catalogo.emparejar

# Prioridad de indexadores con margen (decisión de Javier, 24 dic 2026): entre los
# releases aceptados cuya puntuación quede a MARGEN_PRIORIDAD puntos o menos de la
# mejor, gana el del indexador con menor número de prioridad (PuntoTorrent y
# UnionFansub antes que HD-Olimpo). 10 puntos es un salto de resolución (720→1080);
# el castellano vale 25, así que un release en castellano sigue imponiéndose a uno
# sin él aunque venga del indexador prioritario. Si el mejor release supera a los
# demás por más del margen, gana el mejor: la prioridad no tapa una diferencia clara.
MARGEN_PRIORIDAD = 10.0
PRIORIDAD_POR_DEFECTO = 25  # la de la columna indexador.prioridad cuando no consta


@dataclass
class InfoRelease:
    titulo: str = ""
    anio: int | None = None
    temporadas: list[int] = field(default_factory=list)
    episodios: list[int] = field(default_factory=list)
    es_pack: bool = False
    fuente: str | None = None
    resolucion: int | None = None
    idiomas: list[str] = field(default_factory=list)  # audio: 'es', 'es-419', 'en', ...
    subtitulos: list[str] = field(default_factory=list)
    proper: bool = False
    repack: bool = False
    grupo: str | None = None


def info_desde(parseo: Any) -> InfoRelease:
    """Adapta el ReleaseInfo del catálogo (o un dict) a InfoRelease."""
    get = parseo.get if isinstance(parseo, dict) else (lambda k, d=None: getattr(parseo, k, d))
    res = get("resolucion")
    if isinstance(res, str):
        res = int("".join(c for c in res if c.isdigit()) or 0) or None
    fuente = get("fuente")
    return InfoRelease(
        titulo=get("titulo", "") or "",
        anio=get("anio"),
        temporadas=list(get("temporadas", []) or []),
        episodios=list(get("episodios", []) or []),
        es_pack=bool(get("es_pack", False)),
        fuente=str(fuente).lower().replace("-", "").replace(" ", "") if fuente else None,
        resolucion=res,
        idiomas=list(get("idiomas", None) or get("idiomas_audio", []) or []),
        subtitulos=list(get("subtitulos", []) or []),
        proper=bool(get("proper", False)),
        repack=bool(get("repack", False)),
        grupo=get("grupo"),
    )


@dataclass
class PerfilDecision:
    """Vista de decision.perfil."""

    calidades: list[str] = field(default_factory=lambda: ["any"])  # 'any' o '720p','1080p',...
    max_mb_minuto: float | None = 100.0  # 100 películas, 130 series
    idioma_requerido: str | None = None  # 'es' exige audio castellano conocido
    preferir_castellano: bool = True
    permitir_packs: bool = True


@dataclass
class Objetivo:
    tipo: str  # 'pelicula' | 'serie'
    anio: int | None = None
    temporada: int | None = None
    episodios: list[int] = field(default_factory=list)  # vacío = temporada completa
    duracion_minutos: int | None = None  # total esperado del contenido buscado


@dataclass
class Evaluacion:
    release: ReleaseIndexador
    info: InfoRelease
    emparejamiento: float
    puntuacion: float = 0.0
    rechazo: str | None = None

    @property
    def aceptada(self) -> bool:
        return self.rechazo is None


def _es_castellano(idiomas: Iterable[str]) -> bool:
    return any(i.lower() in ("es", "es-es", "spa", "castellano") for i in idiomas)


def evaluar(
    release: ReleaseIndexador,
    info: InfoRelease,
    emparejamiento: float,
    objetivo: Objetivo,
    perfil: PerfilDecision,
) -> Evaluacion:
    ev = Evaluacion(release, info, emparejamiento)

    def rechazar(motivo: str) -> Evaluacion:
        ev.rechazo = motivo
        return ev

    if info.fuente in FUENTES_PROHIBIDAS:
        return rechazar(f"fuente prohibida: {info.fuente}")
    if release.seeders is not None and release.seeders <= 0:
        return rechazar("sin seeders")
    if emparejamiento < UMBRAL_EMPAREJAMIENTO:
        return rechazar(f"no coincide con la obra ({emparejamiento:.2f})")
    if objetivo.anio and info.anio and abs(objetivo.anio - info.anio) > 1 and objetivo.tipo == "pelicula":
        return rechazar(f"año distinto ({info.anio})")

    if objetivo.tipo == "serie":
        if objetivo.temporada is not None and info.temporadas and objetivo.temporada not in info.temporadas:
            return rechazar("otra temporada")
        if objetivo.episodios:
            if info.episodios:
                if not set(objetivo.episodios) <= set(info.episodios):
                    return rechazar("no contiene los episodios buscados")
            elif not (info.es_pack and perfil.permitir_packs):
                return rechazar("sin episodio y no es pack")
        elif info.episodios and not info.es_pack:
            return rechazar("episodio suelto; se busca la temporada")
    elif info.temporadas or info.episodios:
        return rechazar("parece una serie")

    calidades = [c.lower() for c in perfil.calidades]
    if "any" not in calidades:
        etiqueta = f"{info.resolucion}p" if info.resolucion else None
        if etiqueta not in calidades:
            return rechazar(f"calidad no permitida: {etiqueta or 'desconocida'}")

    if perfil.max_mb_minuto and release.tamano and objetivo.duracion_minutos:
        mb_min = release.tamano / 1024**2 / objetivo.duracion_minutos
        if mb_min > perfil.max_mb_minuto:
            return rechazar(f"demasiado grande: {mb_min:.0f} MB/min")

    castellano = _es_castellano(info.idiomas)
    if perfil.idioma_requerido == "es" and info.idiomas and not castellano:
        return rechazar("sin audio castellano")

    p = PUNTOS_RESOLUCION.get(info.resolucion or 0, 0)
    p += PUNTOS_FUENTE.get(info.fuente or "", 0)
    if perfil.preferir_castellano and castellano:
        p += 25
    if castellano and len(set(info.idiomas)) > 1:
        p += 5  # dual
    if info.proper or info.repack:
        p += 3
    p += min(10.0, 3 * math.log10(1 + (release.seeders or 0)))
    if release.factor_descarga < 1:
        p += 2
    p += 10 * emparejamiento
    ev.puntuacion = round(p, 2)
    return ev


def elegir(evaluaciones: Iterable[Evaluacion],
           prioridades: dict[int, int] | None = None) -> Evaluacion | None:
    """El mejor release aceptado; con `prioridades` ({indexador_id: prioridad}),
    el de menor prioridad entre los que están dentro del margen de la mejor
    puntuación (ver MARGEN_PRIORIDAD). Sin mapa, comportamiento clásico."""
    aceptadas = [e for e in evaluaciones if e.aceptada]
    if not aceptadas:
        return None
    if not prioridades:
        return max(
            aceptadas,
            key=lambda e: (e.puntuacion, e.release.seeders or 0, -(e.release.tamano or 0)),
        )
    mejor_puntuacion = max(e.puntuacion for e in aceptadas)
    en_margen = [e for e in aceptadas if e.puntuacion >= mejor_puntuacion - MARGEN_PRIORIDAD]
    return min(
        en_margen,
        key=lambda e: (
            prioridades.get(e.release.indexador_id, PRIORIDAD_POR_DEFECTO),
            -e.puntuacion, -(e.release.seeders or 0), e.release.tamano or 0,
        ),
    )
