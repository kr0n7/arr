"""Temporadas y episodios tal como los ve la GUI en la ficha de una serie.

Si la obra tiene mapa de temporadas oficiales (manual > TVDB > grupo «Seasons» de TMDB),
las temporadas que se muestran son las oficiales: «Los diarios de la boticaria» sale con
3 temporadas aunque TMDB la tenga como una sola. Cada episodio lleva además su número TMDB,
que es el que se manda al pedirlo (la base de datos y el motor trabajan en numeración TMDB).

Estado por episodio: disponible (fichero), descargando (descarga activa del episodio),
pedido (petición activa que lo incluye), vigilado, no_disponible.
"""

from __future__ import annotations

import asyncio
from datetime import date

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow.models import biblioteca as b
from sparrow.models import catalogo as m
from sparrow.models import descargas as d
from sparrow.models import peticiones as p

from . import dependencias
from .modelos import Obra, Temporada
from .numeracion import MapaTemporadas, elegir_grupo_tracker

ACTIVAS = ("encolada", "descargando")


class EpisodioFicha(BaseModel):
    temporada: int                  # como se muestra (oficial si hay mapa)
    numero: int
    tmdb_temporada: int             # el que se manda al pedir
    tmdb_numero: int
    absoluto: int | None = None
    titulo: str | None = None
    fecha_emision: date | None = None
    estado: str = "no_disponible"


class TemporadaFicha(BaseModel):
    numero: int
    nombre: str | None = None
    episodios: int = 0
    fecha_emision: date | None = None
    estado: str = "no_disponible"
    # Detalle del estado: emitidos que se siguen y no tienen fichero, y fecha
    # del siguiente episodio futuro de la temporada (si se conoce).
    faltan_emitidos: int = 0
    proximo_episodio: date | None = None
    tmdb_temporadas: list[int] = Field(default_factory=list)  # temporadas TMDB que cubre
    lista: list[EpisodioFicha] = Field(default_factory=list)  # vacía = pedir con /episodios


def numerar(eps: list[EpisodioFicha], mapa: MapaTemporadas | None) -> list[EpisodioFicha]:
    """Absoluto secuencial (sin especiales, como `absolutos_secuenciales`, la misma escala que
    los tramos del mapa) y numeración mostrada. Episodios fuera de los tramos: si van después
    del último, siguen en esa temporada (episodios nuevos posteriores al grupo); si no, TMDB."""
    n = 0
    for e in sorted(eps, key=lambda e: (e.tmdb_temporada, e.tmdb_numero)):
        if e.tmdb_temporada == 0:
            e.temporada, e.numero, e.absoluto = 0, e.tmdb_numero, None
            continue
        n += 1
        e.absoluto = n
        e.temporada, e.numero = e.tmdb_temporada, e.tmdb_numero
        if mapa and mapa.tramos:
            if (oficial := mapa.desde_absoluto(n)) is not None:
                e.temporada, e.numero = oficial
            else:
                ult = mapa.tramos[-1]
                if ult.hasta is not None and n > ult.hasta:
                    e.temporada, e.numero = ult.temporada, ult.primer_episodio + (n - ult.desde)
    return sorted(eps, key=lambda e: (e.temporada == 0, e.temporada, e.numero))


def estado_temporada(eps: list[EpisodioFicha]) -> str:
    hoy = date.today()
    emitidos = [e for e in eps if e.fecha_emision is not None and e.fecha_emision <= hoy] or eps
    estados = {e.estado for e in eps}
    if emitidos and all(e.estado == "disponible" for e in emitidos):
        return "disponible"
    for est in ("descargando",):
        if est in estados:
            return est
    if "disponible" in estados:
        return "parcial"
    for est in ("pedido", "vigilado"):
        if est in estados:
            return est
    return "no_disponible"


def detalle_temporada(eps: list[EpisodioFicha]) -> tuple[int, date | None]:
    """(faltan_emitidos, proximo_episodio) de una temporada desde sus episodios.
    Cuentan los emitidos que se siguen (con algún estado distinto de
    no_disponible); si no se sigue ninguno, cuentan todos los emitidos."""
    hoy = date.today()
    emitidos = [e for e in eps if e.fecha_emision is not None and e.fecha_emision <= hoy]
    seguidos = [e for e in emitidos if e.estado != "no_disponible"] or emitidos
    faltan = sum(1 for e in seguidos if e.estado != "disponible")
    futuros = [e.fecha_emision for e in eps if e.fecha_emision is not None and e.fecha_emision > hoy]
    return faltan, (min(futuros) if futuros else None)


def agrupar(eps: list[EpisodioFicha], nombres: dict[int, str | None] | None = None,
            con_lista: bool = True) -> list[TemporadaFicha]:
    por: dict[int, list[EpisodioFicha]] = {}
    for e in eps:
        por.setdefault(e.temporada, []).append(e)
    res = []
    for numero in sorted(por, key=lambda n: (n == 0, n)):
        lista = por[numero]
        fechas = [e.fecha_emision for e in lista if e.fecha_emision]
        faltan, proximo = detalle_temporada(lista)
        res.append(TemporadaFicha(
            numero=numero, nombre=(nombres or {}).get(numero) or ("Especiales" if numero == 0 else f"Temporada {numero}"),
            episodios=len(lista), fecha_emision=min(fechas) if fechas else None, estado=estado_temporada(lista),
            faltan_emitidos=faltan, proximo_episodio=proximo,
            tmdb_temporadas=sorted({e.tmdb_temporada for e in lista}), lista=lista if con_lista else []))
    return res


async def episodios_bd(s: AsyncSession, obra_id: int) -> list[EpisodioFicha]:
    """Episodios de una obra de la biblioteca con su estado (numeración TMDB, sin numerar)."""
    filas = (await s.execute(
        select(m.Episodio, m.Temporada.numero).join(m.Temporada, m.Temporada.id == m.Episodio.temporada_id)
        .where(m.Episodio.obra_id == obra_id))).all()
    if not filas:
        return []
    obra_vigilada = (await s.execute(select(m.Obra.vigilada).where(m.Obra.id == obra_id))).scalar_one()
    con_fichero = set((await s.execute(
        select(b.Fichero.episodio_id).where(b.Fichero.obra_id == obra_id, b.Fichero.episodio_id.is_not(None))
    )).scalars())
    bajando = set((await s.execute(
        select(d.Descarga.episodio_id).where(d.Descarga.obra_id == obra_id, d.Descarga.episodio_id.is_not(None),
                                             d.Descarga.estado.in_(ACTIVAS)))).scalars())
    pets = (await s.execute(select(p.Peticion).where(
        p.Peticion.obra_id == obra_id, p.Peticion.estado.in_(p.ESTADOS_ACTIVOS)))).scalars().all()
    pedidos_t: set[int] = set()
    pedidos_e: set[tuple[int, int]] = set()
    for pet in pets:
        sueltas = {e.temporada for e in pet.episodios}
        pedidos_e |= {(e.temporada, e.numero) for e in pet.episodios}
        pedidos_t |= {t.numero for t in pet.temporadas if t.numero not in sueltas}
        if not pet.temporadas and not pet.episodios:
            pedidos_t |= {t for _, t in filas if t > 0}  # serie entera
    res = []
    for e, t in filas:
        if e.id in con_fichero:
            estado = "disponible"
        elif e.id in bajando:
            estado = "descargando"
        elif t in pedidos_t or (t, e.numero) in pedidos_e:
            estado = "pedido"
        elif e.vigilado and obra_vigilada:
            estado = "vigilado"
        else:
            estado = "no_disponible"
        res.append(EpisodioFicha(temporada=t, numero=e.numero, tmdb_temporada=t, tmdb_numero=e.numero,
                                 titulo=e.titulo, fecha_emision=e.fecha_emision, estado=estado))
    return res


def episodios_tmdb(temporadas: list[Temporada]) -> list[EpisodioFicha]:
    return [EpisodioFicha(temporada=t.numero, numero=e.numero, tmdb_temporada=t.numero, tmdb_numero=e.numero,
                          titulo=e.titulo, fecha_emision=e.fecha_emision)
            for t in temporadas for e in t.episodios]


def puede_tener_mapa(obra: Obra) -> bool:
    return bool(elegir_grupo_tracker(obra.grupos_episodios)) or bool(dependencias.cliente_tvdb() and obra.ids.tvdb)


async def temporadas_tmdb(cat, obra: Obra) -> list[Temporada]:
    return list(await asyncio.gather(*(cat.temporada(obra.tmdb_id, t.numero) for t in obra.temporadas)))
