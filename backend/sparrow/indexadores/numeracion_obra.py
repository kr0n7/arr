"""Numeración de una serie para buscar, decidir e importar.

La base de datos y las peticiones van en numeración TMDB, pero los trackers publican con la
oficial (TVDB): «Los diarios de la boticaria» es en TMDB una temporada de 60 episodios y en
HD-Olimpo «S03E06» (= TMDB S01E54). Con el mapa de temporadas de la obra
(catalogo.obra.mapa_temporadas) se traduce en los dos sentidos:

- consulta: episodio TMDB → temporada oficial (HD-Olimpo solo devuelve S03 si se pide la 3);
- release: «S03E06», «S01E54» o el absoluto «- 54» → episodio TMDB (1, 54).

Absolutos: secuenciales por emisión sin especiales, la misma escala que los tramos del mapa
(`catalogo.numeracion.absolutos_secuenciales`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow.catalogo.numeracion import MapaTemporadas
from sparrow.catalogo.parser import ReleaseInfo
from sparrow.models import Episodio, Obra, Temporada


# «2nd Season - 06», «Season 2 - 06», «2ª temporada - 06»: el parser lo toma como absoluto 6.
_RX_TEMPORADA_TEXTO = re.compile(
    r"(?i)\b(\d{1,2})\s*(?:st|nd|rd|th)\s+season\b|\bseason\s*(\d{1,2})\b|\b(\d{1,2})\s*(?:ª|a)?\s*temporada\b")


def _temporada_en_texto(nombre: str) -> int | None:
    m = _RX_TEMPORADA_TEXTO.search(nombre or "")
    return int(next(g for g in m.groups() if g)) if m else None


@dataclass
class Numeracion:
    mapa: MapaTemporadas | None = None
    absolutos: dict[tuple[int, int], int] = field(default_factory=dict)  # TMDB (t, e) -> absoluto
    tmdb: set[tuple[int, int]] = field(default_factory=set)  # todos los (t, e) TMDB, especiales incluidos

    @property
    def indice(self) -> dict[int, tuple[int, int]]:
        return {a: k for k, a in self.absolutos.items()}

    @property
    def con_mapa(self) -> bool:
        return bool(self.mapa and self.mapa.tramos)

    @classmethod
    def desde(cls, mapa: dict | MapaTemporadas | None, episodios: list[tuple[int, int]]) -> Numeracion:
        if isinstance(mapa, dict):
            mapa = MapaTemporadas.model_validate(mapa)
        absolutos, n = {}, 0
        for t, e in sorted(episodios):
            if t > 0:
                n += 1
                absolutos[(t, e)] = n
        return cls(mapa=mapa, absolutos=absolutos, tmdb=set(episodios))

    def oficial(self, temporada: int, episodio: int) -> tuple[int, int]:
        """Episodio TMDB → como lo nombra el tracker. Sin mapa (o fuera de él), igual."""
        if self.con_mapa and (a := self.absolutos.get((temporada, episodio))) is not None:
            if (o := self.mapa.desde_absoluto(a)) is not None:
                return o
        return temporada, episodio

    def episodios_tmdb(self, info: ReleaseInfo) -> list[tuple[int, int]] | None:
        """Episodios TMDB que cubre un release. None = el release no trae numeración
        (se deja como está); [] = trae numeración que no corresponde a ningún episodio."""
        indice = self.indice
        desde_texto = False
        if info.episodio_absoluto is not None and not info.episodios:
            if (s := _temporada_en_texto(info.nombre)) is not None:
                # «2nd Season - 06»: episodio 6 de la temporada oficial 2, no el absoluto 6.
                info = info.model_copy(update={"temporadas": [s], "episodios": [info.episodio_absoluto],
                                               "episodio_absoluto": None})
                desde_texto = True
            else:
                ep = indice.get(info.episodio_absoluto)
                return [ep] if ep else []
        if not info.temporadas and not info.episodios:
            return None
        if not self.con_mapa:
            if desde_texto:
                return sorted({(t, e) for t in info.temporadas for e in info.episodios if (t, e) in self.tmdb})
            return None  # sin mapa el tracker numera como TMDB: nada que traducir
        pares: list[tuple[int, int]] = []
        maximo = max(indice) if indice else 0
        if info.episodios:
            for s in info.temporadas or [1]:
                for e in info.episodios:
                    a = self.mapa.a_absoluto(s, e)
                    if a is not None and a in indice:
                        pares.append(indice[a])      # «S03E06» oficial
                    elif (s, e) in self.tmdb:
                        pares.append((s, e))         # «S01E54» en numeración TMDB
        else:  # pack de temporada(s)
            for s in info.temporadas:
                abs_ = self.mapa.absolutos_de_temporada(s, maximo)
                if abs_:
                    pares += [indice[a] for a in abs_ if a in indice]
                else:
                    pares += sorted(k for k in self.tmdb if k[0] == s)
        return sorted(set(pares))

    def a_tmdb(self, info: ReleaseInfo) -> ReleaseInfo:
        """Copia del release en numeración TMDB (temporadas y episodios). Un pack oficial
        se expresa como la lista de sus episodios TMDB, con es_pack."""
        pares = self.episodios_tmdb(info)
        if pares is None:
            return info
        if not pares:
            return info.model_copy(update={"temporadas": [-1], "episodios": [], "es_pack": False})
        pack = info.es_pack or (not info.episodios and info.episodio_absoluto is None)
        return info.model_copy(update={
            "temporadas": sorted({t for t, _ in pares}), "episodios": [e for _, e in pares], "es_pack": pack,
        })


async def numeracion_de(s: AsyncSession, obra: Obra) -> Numeracion:
    if obra.tipo != "serie":
        return Numeracion()
    filas = (await s.execute(
        select(Temporada.numero, Episodio.numero).join(Episodio, Episodio.temporada_id == Temporada.id)
        .where(Temporada.obra_id == obra.id))).all()
    return Numeracion.desde(obra.mapa_temporadas, [(t, e) for t, e in filas])
