"""Estado de cada obra TMDB en la biblioteca, para las tarjetas de la GUI.

no_disponible: no está en la biblioteca, o está sin vigilar y sin ficheros.
vigilado: vigilada (Sonarr/Radarr la seguían o la sigue Sparrow) pero sin petición activa
          ni ficheros: se descargará sola cuando salga, nadie la ha pedido.
pedido: tiene una petición activa (pendiente, aprobada o buscando) y aún no hay ficheros.
descargando: petición en `descargando` o descarga en curso.
parcial: hay ficheros, pero faltan episodios emitidos (o hay ficheros sin casar con episodio).
disponible: película con fichero, o serie con todos los episodios emitidos vigilados
            (si no vigila ninguno, todos los emitidos).

Detalle que acompaña al estado de una serie (campos nuevos, sin cambiar los
valores de `estado`): en_emision (sigue en emisión según TMDB), faltan_emitidos
(episodios ya emitidos que cuentan para el estado y no tienen fichero) y
proximo_episodio (fecha del siguiente episodio futuro conocido en la BD).
Con ellos la GUI distingue «Completa» de «En emisión · al día» y cuantifica
el «Parcial».
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable

from sqlalchemy import func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow.models import biblioteca as b
from sparrow.models import catalogo as m
from sparrow.models import descargas as d
from sparrow.models import peticiones as p

from .modelos import TipoObra


EN_EMISION = ("Returning Series", "In Production")


@dataclass
class EstadoObra:
    obra_id: int
    estado: str
    peticion_id: int | None = None
    por_temporada: dict[int, str] | None = None
    en_emision: bool = False
    faltan_emitidos: int = 0
    proximo_episodio: date | None = None
    faltan_por_temporada: dict[int, int] | None = None
    proximo_por_temporada: dict[int, date] | None = None


async def estados(s: AsyncSession, claves: Iterable[tuple[TipoObra, int]],
                  por_temporada: bool = False) -> dict[tuple[TipoObra, int], EstadoObra]:
    claves = [(t.value, i) for t, i in claves]
    if not claves:
        return {}
    obras = (await s.execute(select(m.Obra.id, m.Obra.tipo, m.Obra.tmdb_id, m.Obra.vigilada, m.Obra.estado_tmdb)
                             .where(tuple_(m.Obra.tipo, m.Obra.tmdb_id).in_(claves)))).all()
    if not obras:
        return {}
    ids = [o.id for o in obras]

    peticiones = {r.obra_id: (r.id, r.estado) for r in (await s.execute(
        select(p.Peticion.obra_id, p.Peticion.id, p.Peticion.estado)
        .where(p.Peticion.obra_id.in_(ids), p.Peticion.estado.in_(p.ESTADOS_ACTIVOS))
        .order_by(p.Peticion.creada))).all()}
    descargando = set((await s.execute(
        select(d.Descarga.obra_id).where(d.Descarga.obra_id.in_(ids), d.Descarga.estado.in_(("encolada", "descargando")))
    )).scalars())

    # Ficheros: películas por obra; series por episodio emitido y temporada.
    con_fichero = dict((await s.execute(
        select(b.Fichero.obra_id, func.count(b.Fichero.id))
        .where(b.Fichero.obra_id.in_(ids)).group_by(b.Fichero.obra_id))).all())
    hoy = date.today()
    # Por obra y temporada TMDB (>0): emitidos y con fichero, totales y solo vigilados.
    emitidos_q = (
        select(m.Episodio.obra_id, m.Temporada.numero, m.Episodio.vigilado, func.count())
        .join(m.Temporada, m.Temporada.id == m.Episodio.temporada_id)
        .where(m.Episodio.obra_id.in_(ids), m.Temporada.numero > 0,
               m.Episodio.fecha_emision.is_not(None), m.Episodio.fecha_emision <= hoy)
        .group_by(m.Episodio.obra_id, m.Temporada.numero, m.Episodio.vigilado)
    )
    tiene_q = (
        select(b.Fichero.obra_id, m.Temporada.numero, m.Episodio.vigilado, func.count(func.distinct(b.Fichero.episodio_id)))
        .join(m.Episodio, m.Episodio.id == b.Fichero.episodio_id)
        .join(m.Temporada, m.Temporada.id == m.Episodio.temporada_id)
        .where(b.Fichero.obra_id.in_(ids), m.Temporada.numero > 0, m.Episodio.fecha_emision <= hoy)
        .group_by(b.Fichero.obra_id, m.Temporada.numero, m.Episodio.vigilado)
    )
    # cuentas[obra][temporada] = [emitidos, emitidos_vigilados, con_fichero, con_fichero_vigilados]
    cuentas: dict[int, dict[int, list[int]]] = {}
    for obra_id, temporada, vig, n in (await s.execute(emitidos_q)).all():
        c = cuentas.setdefault(obra_id, {}).setdefault(temporada, [0, 0, 0, 0])
        c[0] += n
        c[1] += n if vig else 0
    for obra_id, temporada, vig, n in (await s.execute(tiene_q)).all():
        c = cuentas.setdefault(obra_id, {}).setdefault(temporada, [0, 0, 0, 0])
        c[2] += n
        c[3] += n if vig else 0
    # Siguiente episodio futuro conocido (temporada > 0), por obra y temporada.
    futuros_q = (
        select(m.Episodio.obra_id, m.Temporada.numero, func.min(m.Episodio.fecha_emision))
        .join(m.Temporada, m.Temporada.id == m.Episodio.temporada_id)
        .where(m.Episodio.obra_id.in_(ids), m.Temporada.numero > 0,
               m.Episodio.fecha_emision.is_not(None), m.Episodio.fecha_emision > hoy)
        .group_by(m.Episodio.obra_id, m.Temporada.numero)
    )
    proximos: dict[int, dict[int, date]] = {}
    for obra_id, temporada, fecha in (await s.execute(futuros_q)).all():
        proximos.setdefault(obra_id, {})[temporada] = fecha

    res: dict[tuple[TipoObra, int], EstadoObra] = {}
    for o in obras:
        pet = peticiones.get(o.id)
        base = "pedido" if pet else ("vigilado" if o.vigilada else "no_disponible")
        if pet and pet[1] == "descargando" or o.id in descargando:
            base = "descargando"
        if o.tipo == TipoObra.PELICULA.value:
            estado = "disponible" if con_fichero.get(o.id) else base
            temporadas = None
            detalle = {}
        else:
            por_t = cuentas.get(o.id, {})
            total = [sum(c[i] for c in por_t.values()) for i in range(4)]
            estado = estado_serie(total, base)
            if estado == base and con_fichero.get(o.id) and base != "descargando":
                estado = "parcial"  # ficheros que no casan con ningún episodio emitido
            if estado == "parcial" and base == "descargando":
                estado = "descargando"
            temporadas = ({n: estado_serie(c, base) for n, c in por_t.items()} if por_temporada else None)
            prox_t = proximos.get(o.id, {})
            detalle = {
                "en_emision": o.estado_tmdb in EN_EMISION,
                "faltan_emitidos": faltan_de(total),
                "proximo_episodio": min(prox_t.values()) if prox_t else None,
                "faltan_por_temporada": ({n: faltan_de(c) for n, c in por_t.items()} if por_temporada else None),
                "proximo_por_temporada": (dict(prox_t) if por_temporada else None),
            }
        res[(TipoObra(o.tipo), o.tmdb_id)] = EstadoObra(
            o.id, estado, pet[0] if pet else None, temporadas, **detalle)
    return res


def faltan_de(c: list[int]) -> int:
    """Episodios emitidos que cuentan para el estado y no tienen fichero.
    Misma referencia que estado_serie: los vigilados si vigila alguno; si no, todos."""
    emitidos, vigilados, tiene, tiene_vig = c
    if vigilados:
        return max(0, vigilados - tiene_vig)
    return max(0, emitidos - tiene)


def estado_serie(c: list[int], base: str) -> str:
    """c = [emitidos, emitidos_vigilados, con_fichero, con_fichero_vigilados]."""
    emitidos, vigilados, tiene, tiene_vig = c
    if not tiene:
        return base
    if (vigilados and tiene_vig >= vigilados) or (emitidos and tiene >= emitidos):
        return "disponible"
    return "parcial"
