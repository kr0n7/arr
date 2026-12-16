"""Estado de cada obra TMDB en la biblioteca, para las tarjetas de la GUI.

no_disponible: no está en la biblioteca.
pedido: está vigilada o tiene petición activa, pero aún no hay ficheros.
descargando: petición en `descargando` o descarga en curso.
parcial: serie con parte de los episodios emitidos.
disponible: película con fichero, o serie con todos los episodios emitidos vigilados.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable

from sqlalchemy import func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from ecoarr.models import biblioteca as b
from ecoarr.models import catalogo as m
from ecoarr.models import descargas as d
from ecoarr.models import peticiones as p

from .modelos import TipoObra


@dataclass
class EstadoObra:
    obra_id: int
    estado: str
    peticion_id: int | None = None
    por_temporada: dict[int, str] | None = None


def _estado(tiene: int, esperados: int, base: str) -> str:
    if esperados and tiene >= esperados:
        return "disponible"
    if tiene:
        return "parcial"
    return base


async def estados(s: AsyncSession, claves: Iterable[tuple[TipoObra, int]],
                  por_temporada: bool = False) -> dict[tuple[TipoObra, int], EstadoObra]:
    claves = [(t.value, i) for t, i in claves]
    if not claves:
        return {}
    obras = (await s.execute(select(m.Obra.id, m.Obra.tipo, m.Obra.tmdb_id, m.Obra.vigilada)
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
    emitidos_q = (
        select(m.Episodio.obra_id, m.Temporada.numero, func.count())
        .join(m.Temporada, m.Temporada.id == m.Episodio.temporada_id)
        .where(m.Episodio.obra_id.in_(ids), m.Temporada.numero > 0, m.Episodio.vigilado.is_(True),
               m.Episodio.fecha_emision.is_not(None), m.Episodio.fecha_emision <= hoy)
        .group_by(m.Episodio.obra_id, m.Temporada.numero)
    )
    emitidos: dict[int, dict[int, int]] = {}
    for obra_id, temporada, n in (await s.execute(emitidos_q)).all():
        emitidos.setdefault(obra_id, {})[temporada] = n
    tiene_q = (
        select(b.Fichero.obra_id, m.Temporada.numero, func.count(func.distinct(b.Fichero.episodio_id)))
        .join(m.Episodio, m.Episodio.id == b.Fichero.episodio_id)
        .join(m.Temporada, m.Temporada.id == m.Episodio.temporada_id)
        .where(b.Fichero.obra_id.in_(ids), m.Temporada.numero > 0, m.Episodio.vigilado.is_(True),
               m.Episodio.fecha_emision <= hoy)
        .group_by(b.Fichero.obra_id, m.Temporada.numero)
    )
    tiene: dict[int, dict[int, int]] = {}
    for obra_id, temporada, n in (await s.execute(tiene_q)).all():
        tiene.setdefault(obra_id, {})[temporada] = n

    res: dict[tuple[TipoObra, int], EstadoObra] = {}
    for o in obras:
        pet = peticiones.get(o.id)
        base = "pedido" if (pet or o.vigilada) else "no_disponible"
        if pet and pet[1] == "descargando" or o.id in descargando:
            base = "descargando"
        if o.tipo == TipoObra.PELICULA.value:
            estado = "disponible" if con_fichero.get(o.id) else base
            temporadas = None
        else:
            em, ti = emitidos.get(o.id, {}), tiene.get(o.id, {})
            estado = _estado(sum(ti.values()), sum(em.values()), base)
            if estado == "parcial" and base == "descargando":
                estado = "descargando"
            temporadas = ({n: _estado(ti.get(n, 0), em.get(n, 0), base) for n in em} if por_temporada else None)
        res[(TipoObra(o.tipo), o.tmdb_id)] = EstadoObra(o.id, estado, pet[0] if pet else None, temporadas)
    return res
