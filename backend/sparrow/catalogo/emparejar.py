"""Emparejar releases con obras y generar consultas por texto.

`emparejar` compara el título del release contra TODOS los alias de la obra
(es-ES, original, alternativos, traducciones) y el año, no contra un único
título como Sonarr/Radarr. `consultas_texto` genera las búsquedas por texto
para indexadores sin ids (PuntoTorrent), ordenadas y limitadas para no
gastar presupuesto.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Protocol

from .modelos import OrigenAlias, TipoObra
from .normalizar import normalizar, quitar_tildes, similitud
from .parser import ReleaseInfo

UMBRAL = 0.85


class AliasLike(Protocol):
    titulo: str
    normalizado: str


class ObraLike(Protocol):
    tipo: TipoObra
    titulo: str
    titulo_original: str
    anio: int | None
    alias: list  # list[AliasLike]


@dataclass
class Emparejamiento:
    puntuacion: float      # 0..1
    coincide: bool
    alias: str | None
    motivo: str | None = None


def _claves_obra(obra: ObraLike) -> list[tuple[str, str]]:
    claves = [(normalizar(obra.titulo), obra.titulo), (normalizar(obra.titulo_original), obra.titulo_original)]
    for a in obra.alias or []:
        n = getattr(a, "normalizado", None) or getattr(a, "titulo_normalizado", None) or normalizar(a.titulo)
        claves.append((n, a.titulo))
    vistos: set[str] = set()
    res = []
    for n, t in claves:
        if n and n not in vistos:
            vistos.add(n)
            res.append((n, t))
    return res


def _sin_anio_final(n: str) -> str:
    return re.sub(r"\s(19|20)\d{2}$", "", n)


def emparejar(release: ReleaseInfo, obra: ObraLike, umbral: float = UMBRAL) -> Emparejamiento:
    candidatos = [release.titulo_normalizado]
    if release.titulo_alternativo:
        candidatos.append(normalizar(release.titulo_alternativo))
    candidatos += [_sin_anio_final(c) for c in candidatos if _sin_anio_final(c) != c]

    mejor, alias = 0.0, None
    for n_obra, t_obra in _claves_obra(obra):
        for c in candidatos:
            s = max(similitud(c, n_obra), similitud(c, _sin_anio_final(n_obra)))
            if s > mejor:
                mejor, alias = s, t_obra

    motivo = None
    puntuacion = mejor
    # Tipo: un release con temporada/episodio no es una película.
    if obra.tipo == TipoObra.PELICULA and release.es_serie:
        return Emparejamiento(round(puntuacion * 0.5, 4), False, alias, "es_serie")
    if obra.tipo == TipoObra.SERIE and not release.es_serie and release.anio and obra.anio and release.anio != obra.anio:
        puntuacion *= 0.9
    # Año: ±1 tolerado (estreno en España vs. original); más, se rechaza.
    if release.anio and obra.anio:
        diferencia = abs(release.anio - obra.anio)
        if diferencia == 1:
            puntuacion -= 0.03
        elif diferencia > 1 and obra.tipo == TipoObra.PELICULA:
            return Emparejamiento(round(puntuacion * 0.6, 4), False, alias, "anio")
    puntuacion = round(max(puntuacion, 0.0), 4)
    coincide = puntuacion >= umbral
    if not coincide:
        motivo = "titulo"
    return Emparejamiento(puntuacion, coincide, alias, motivo)


def _texto_busqueda(titulo: str, sin_tildes: bool) -> str:
    t = quitar_tildes(titulo) if sin_tildes else titulo
    t = re.sub(r"[:;,!?¿¡\"“”«»()\[\]]", " ", t)
    t = re.sub(r"\s[-–]\s", " ", t)
    t = t.replace("&", "y")
    return re.sub(r"\s+", " ", t).strip()


_PRIORIDAD_ORIGEN = {
    OrigenAlias.ES: 0, OrigenAlias.ORIGINAL: 1, OrigenAlias.MANUAL: 2,
    OrigenAlias.ALTERNATIVO: 3, OrigenAlias.TRADUCCION: 4,
}


def consultas_texto(
    obra: ObraLike,
    temporada: int | None = None,
    episodio: int | None = None,
    max_variantes: int = 2,
    sin_tildes: bool = True,
    sufijo: str | None = None,
) -> list[str]:
    """Consultas por texto en orden de probabilidad: título es-ES, original,
    alias manuales, alternativos (ES/MX) y traducciones.

    Por defecto NO añade «S01E02»: los nombres en español varían
    (S01E02, 1x02, Cap.102, Temporada 1) y una búsqueda solo por título
    trae todos los episodios en una consulta, que luego filtra el parser.
    `sufijo` permite forzarlo: 'sxxexx' → «S01E02», 'temporada' → «Temporada 1»,
    'cap' → «Cap.102».
    """
    titulos: list[tuple[int, str]] = [(0, obra.titulo), (1, obra.titulo_original)]
    for a in obra.alias or []:
        origen = getattr(a, "origen", None)
        try:
            prioridad = _PRIORIDAD_ORIGEN[OrigenAlias(origen)] if origen else 5
        except ValueError:
            prioridad = 5
        pais = getattr(a, "pais", None)
        if prioridad >= 3 and pais not in (None, "", "ES", "MX", "US", "GB"):
            continue
        titulos.append((prioridad, a.titulo))

    consultas: list[str] = []
    vistos: set[str] = set()
    for _, t in sorted(titulos, key=lambda x: x[0]):
        clave = normalizar(t, quitar_articulo=False)
        if not clave or clave in vistos:
            continue
        vistos.add(clave)
        consultas.append(_texto_busqueda(t, sin_tildes))
        if len(consultas) >= max_variantes:
            break

    if sufijo and temporada is not None:
        if sufijo == "sxxexx":
            extra = f"S{temporada:02d}" + (f"E{episodio:02d}" if episodio is not None else "")
        elif sufijo == "temporada":
            extra = f"Temporada {temporada}"
        elif sufijo == "cap" and episodio is not None:
            extra = f"Cap.{temporada}{episodio:02d}"
        else:
            extra = ""
        consultas = [f"{c} {extra}".strip() for c in consultas]
    return consultas


def filtrar_releases(
    releases: Iterable[ReleaseInfo], obra: ObraLike,
    temporada: int | None = None, episodio: int | None = None, umbral: float = UMBRAL,
) -> list[tuple[ReleaseInfo, Emparejamiento]]:
    """Se queda con los releases de la obra (y del episodio/temporada pedidos).
    Un pack de temporada cuenta para cualquier episodio de esa temporada."""
    res = []
    for r in releases:
        e = emparejar(r, obra, umbral)
        if not e.coincide:
            continue
        if temporada is not None:
            if r.temporadas and temporada not in r.temporadas:
                continue
            if not r.temporadas and not r.completa:
                continue
            if episodio is not None and r.episodios and episodio not in r.episodios:
                continue
        res.append((r, e))
    res.sort(key=lambda x: -x[1].puntuacion)
    return res
