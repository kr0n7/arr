"""Numeración de temporadas: TMDB frente a la del tracker (estilo TVDB).

Problema: en anime TMDB y TVDB agrupan distinto. Ejemplo típico: TMDB tiene
una «Temporada 1» de 24 episodios y el tracker publica «S01» (1-12) y
«S02» (13-24); o al revés. Sin traducir, «S02E05» del tracker se toma
como un episodio que en TMDB no existe o es otro.

Solución sin volver a TVDB como catálogo: cada episodio TMDB tiene número
absoluto, y por serie se guarda un mapa de tramos «temporada del tracker →
rango de absolutos». El mapa sale de:
1. un episode group de TMDB que imite el orden TVDB (la comunidad los crea
   con nombres tipo «TVDB Order» / «Seasons (TVDB)»), o
2. una tabla escrita a mano desde la web (`MapaTemporadas.desde_texto`).
Con el mapa, release ↔ episodio TMDB se traduce pasando por el absoluto.
"""

from __future__ import annotations

import re
from typing import Iterable

from pydantic import BaseModel, Field

from .modelos import Episodio, GrupoEpisodios, Temporada
from .parser import ReleaseInfo


class Tramo(BaseModel):
    temporada: int                  # temporada en el tracker
    desde: int                      # primer absoluto (incluido)
    hasta: int | None = None        # último absoluto (incluido); None = abierto
    primer_episodio: int = 1        # cómo numera el tracker el primero (1, o 13 si sigue)


class MapaTemporadas(BaseModel):
    """Se guarda como JSON por obra (y opcionalmente por indexador)."""

    tramos: list[Tramo] = Field(default_factory=list)
    origen: str = "manual"  # "manual" | "tvdb" | "grupo:<id>"
    revisar: str | None = None  # aviso si las fuentes no cuadran

    # --- Construcción -----------------------------------------------------
    @classmethod
    def desde_grupo(
        cls, episodios_grupo: list[Episodio], grupo_id: str,
        absolutos_tmdb: dict[tuple[int, int], int] | None = None,
    ) -> MapaTemporadas:
        """Episodios de `Catalogo.episodios_por_grupo`: temporada = temporada
        del grupo (la del tracker). Cada episodio apunta a su episodio TMDB
        real; con `absolutos_tmdb` ((temporada, episodio) TMDB → absoluto de
        emisión) los tramos quedan en la misma escala que la biblioteca.
        Los especiales (temporada 0 del grupo) no entran en el mapa."""
        tramos: dict[int, Tramo] = {}
        for e in episodios_grupo:
            if e.temporada == 0:
                continue
            a = None
            if absolutos_tmdb is not None and e.tmdb_temporada is not None:
                a = absolutos_tmdb.get((e.tmdb_temporada, e.tmdb_numero))
            elif absolutos_tmdb is None:
                a = e.absoluto
            if a is None:
                continue
            t = tramos.get(e.temporada)
            if t is None:
                tramos[e.temporada] = Tramo(temporada=e.temporada, desde=a, hasta=a)
            else:
                t.desde, t.hasta = min(t.desde, a), max(t.hasta or a, a)
        mapa = cls(tramos=sorted(tramos.values(), key=lambda t: t.desde), origen=f"grupo:{grupo_id}")
        mapa.validar()
        return mapa

    @classmethod
    def desde_tvdb(cls, episodios_tvdb: list[Episodio], total_tmdb: int | None = None) -> MapaTemporadas:
        """Temporadas oficiales de TVDB → tramos de absolutos.

        Se asume el mismo orden de emisión en TMDB y TVDB (sin especiales):
        el episodio n-ésimo oficial es el n-ésimo de TMDB. Si los totales no
        cuadran, `revisar` lo marca para que se vea en la web."""
        oficiales = sorted((e for e in episodios_tvdb if e.temporada > 0), key=lambda e: (e.temporada, e.numero))
        tramos: dict[int, Tramo] = {}
        for n, e in enumerate(oficiales, start=1):
            t = tramos.get(e.temporada)
            if t is None:
                tramos[e.temporada] = Tramo(temporada=e.temporada, desde=n, hasta=n, primer_episodio=e.numero)
            else:
                t.hasta = n
        mapa = cls(tramos=sorted(tramos.values(), key=lambda t: t.desde), origen="tvdb")
        if total_tmdb is not None and total_tmdb != len(oficiales):
            mapa.revisar = f"TVDB tiene {len(oficiales)} episodios y TMDB {total_tmdb}"
        mapa.validar()
        return mapa

    def es_trivial(self, temporadas_tmdb: dict[int, int]) -> bool:
        """True si el mapa coincide con las temporadas de TMDB (no hace falta)."""
        n, esperado = 0, []
        for numero in sorted(k for k in temporadas_tmdb if k > 0):
            esperado.append((numero, n + 1, n + temporadas_tmdb[numero]))
            n += temporadas_tmdb[numero]
        return [(t.temporada, t.desde, t.hasta) for t in self.tramos] == esperado and \
            all(t.primer_episodio == 1 for t in self.tramos)

    @classmethod
    def desde_texto(cls, texto: str) -> MapaTemporadas:
        """Formato para la web, una línea por temporada del tracker:
        ``1: 1-12`` · ``2: 13-24`` · ``3: 25-`` (abierto) · ``2: 13-24 @13``
        (el tracker numera esa temporada empezando en 13)."""
        tramos = []
        for linea in texto.splitlines():
            linea = linea.strip()
            if not linea or linea.startswith("#"):
                continue
            m = re.fullmatch(r"(\d+)\s*:\s*(\d+)\s*-\s*(\d+)?\s*(?:@\s*(\d+))?", linea)
            if not m:
                raise ValueError(f"Línea no válida: {linea!r} (formato «2: 13-24»)")
            tramos.append(Tramo(temporada=int(m[1]), desde=int(m[2]), hasta=int(m[3]) if m[3] else None,
                                primer_episodio=int(m[4]) if m[4] else 1))
        mapa = cls(tramos=sorted(tramos, key=lambda t: t.desde))
        mapa.validar()
        return mapa

    def a_texto(self) -> str:
        return "\n".join(
            f"{t.temporada}: {t.desde}-{t.hasta if t.hasta is not None else ''}"
            + (f" @{t.primer_episodio}" if t.primer_episodio != 1 else "")
            for t in self.tramos)

    def validar(self) -> None:
        previo: Tramo | None = None
        for t in self.tramos:
            if t.hasta is not None and t.hasta < t.desde:
                raise ValueError(f"Temporada {t.temporada}: rango invertido")
            if previo is not None and (previo.hasta is None or previo.hasta >= t.desde):
                raise ValueError(f"Temporadas {previo.temporada} y {t.temporada} se solapan")
            previo = t

    # --- Traducción --------------------------------------------------------
    def a_absoluto(self, temporada: int, episodio: int) -> int | None:
        for t in self.tramos:
            if t.temporada == temporada:
                abs_ = t.desde + (episodio - t.primer_episodio)
                if abs_ < t.desde or (t.hasta is not None and abs_ > t.hasta):
                    return None
                return abs_
        return None

    def desde_absoluto(self, absoluto: int) -> tuple[int, int] | None:
        for t in self.tramos:
            if absoluto >= t.desde and (t.hasta is None or absoluto <= t.hasta):
                return t.temporada, t.primer_episodio + (absoluto - t.desde)
        return None

    def absolutos_de_temporada(self, temporada: int, maximo: int) -> list[int]:
        for t in self.tramos:
            if t.temporada == temporada:
                return list(range(t.desde, (t.hasta if t.hasta is not None else maximo) + 1))
        return []


# Grupos de TMDB que reproducen las temporadas oficiales (las que usan
# TVDB y los trackers). Ej. real: «Los diarios de la boticaria» (TMDB 220542)
# tiene en TMDB 1 temporada de 60 episodios y un grupo «Seasons» (tipo
# Producción) con Specials, Season 1, Season 2 y Season 3. El grupo «Cours»
# (tipo TV) parte en cours de 12, que no son temporadas: no se elige solo.
_RX_GRUPO_TEMPORADAS = re.compile(r"seasons?|temporadas?|tvdb", re.IGNORECASE)
_RX_GRUPO_NO = re.compile(r"cour|arc|absolut|dvd|blu", re.IGNORECASE)


def elegir_grupo_tracker(grupos: Iterable[GrupoEpisodios]) -> GrupoEpisodios | None:
    """Grupo de TMDB con las temporadas oficiales, si lo hay.
    Sin uno claro devuelve None: mejor mapa manual que adivinar."""
    candidatos = [g for g in grupos
                  if g.tipo != 2 and _RX_GRUPO_TEMPORADAS.search(g.nombre) and not _RX_GRUPO_NO.search(g.nombre)]
    if not candidatos:
        return None
    return max(candidatos, key=lambda g: ("tvdb" in g.nombre.lower(), g.tipo == 6, g.num_episodios))


def indice_absolutos(temporadas: list[Temporada], absolutos: dict[tuple[int, int], int] | None = None
                     ) -> dict[int, tuple[int, int]]:
    """absoluto → (temporada TMDB, episodio TMDB). Sin `absolutos`, secuencial
    sobre la emisión sin especiales."""
    res: dict[int, tuple[int, int]] = {}
    if absolutos:
        return {a: k for k, a in absolutos.items()}
    n = 0
    for t in sorted(temporadas, key=lambda t: t.numero):
        if t.numero == 0:
            continue
        for e in sorted(t.episodios, key=lambda e: e.numero):
            n += 1
            res[n] = (e.temporada, e.numero)
    return res


def episodios_tmdb_de_release(
    info: ReleaseInfo, indice: dict[int, tuple[int, int]], mapa: MapaTemporadas | None = None,
) -> list[tuple[int, int]]:
    """Episodios TMDB (temporada, episodio) que cubre un release.

    - Absoluto («Frieren - 17»): directo por el índice.
    - SxxEyy / Cap. con mapa: temporada del tracker → absoluto → TMDB.
    - Pack de temporada con mapa: todos los absolutos del tramo.
    - Sin mapa: se asume que el tracker numera como TMDB.
    """
    maximo = max(indice) if indice else 0
    absolutos: list[int] = []
    if info.episodio_absoluto is not None:
        absolutos = [info.episodio_absoluto]
    elif mapa and mapa.tramos:
        for s in info.temporadas or ([1] if info.episodios else []):
            if info.episodios:
                absolutos += [a for e in info.episodios if (a := mapa.a_absoluto(s, e)) is not None]
            else:
                absolutos += mapa.absolutos_de_temporada(s, maximo)
    else:
        por_tmdb = set(indice.values())
        if info.episodios:
            temporadas = info.temporadas or [1]
            return [(s, e) for s in temporadas for e in info.episodios if (s, e) in por_tmdb]
        return sorted(k for k in por_tmdb if k[0] in info.temporadas)
    return [indice[a] for a in absolutos if a in indice]


def numero_en_tracker(
    temporada: int, episodio: int, absolutos: dict[tuple[int, int], int], mapa: MapaTemporadas | None,
) -> tuple[int, int] | None:
    """Inverso: episodio TMDB → (temporada, episodio) como lo nombra el tracker.
    Sirve para generar consultas con sufijo («S02E05») en ese tracker."""
    if not mapa or not mapa.tramos:
        return temporada, episodio
    a = absolutos.get((temporada, episodio))
    return mapa.desde_absoluto(a) if a is not None else None


def absolutos_desde_grupo(episodios_grupo: list[Episodio], temporadas: list[Temporada]) -> dict[tuple[int, int], int]:
    """Cruza el orden de un episode group con (temporada, episodio) de emisión
    por título y fecha; si no casa, por posición."""
    emision = [e for t in sorted(temporadas, key=lambda t: t.numero) if t.numero > 0 for e in t.episodios]
    res: dict[tuple[int, int], int] = {}
    por_titulo = {(e.titulo or "").strip().lower(): e for e in emision if e.titulo}
    for i, g in enumerate(episodios_grupo):
        e = por_titulo.get((g.titulo or "").strip().lower())
        if e is None and i < len(emision):
            e = emision[i]
        if e is not None and g.absoluto is not None:
            res[(e.temporada, e.numero)] = g.absoluto
    return res


def absolutos_secuenciales(temporadas: list[Temporada]) -> dict[tuple[int, int], int]:
    n = 0
    res = {}
    for t in sorted(temporadas, key=lambda t: t.numero):
        if t.numero == 0:
            continue
        for e in sorted(t.episodios, key=lambda e: e.numero):
            n += 1
            res[(e.temporada, e.numero)] = n
    return res
