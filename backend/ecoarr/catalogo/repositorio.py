"""Persistencia del catálogo sobre las tablas del núcleo (ecoarr.models.catalogo).

- `RepositorioAliasPG`: índice de alias de la biblioteca con pg_trgm
  (`similarity()` sobre alias.titulo_normalizado; extensión creada en la
  migración inicial del núcleo).
- `guardar_obra`: vuelca una ficha TMDB en obra/alias/temporada/episodio sin
  perder lo que decide el usuario (vigilada, raíz, perfil, alias manuales,
  temporadas y episodios vigilados).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable

from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from ecoarr.models import catalogo as m

from .modelos import Episodio, Obra, OrigenAlias, ResultadoBusqueda, Temporada, TipoObra

UMBRAL_TRGM = 0.35


def _resumen(o: m.Obra) -> ResultadoBusqueda:
    return ResultadoBusqueda(
        tmdb_id=o.tmdb_id, tipo=TipoObra(o.tipo), titulo=o.titulo, titulo_original=o.titulo_original or o.titulo,
        anio=o.anio, sinopsis=o.resumen, poster=o.poster, fondo=o.fondo, en_biblioteca=True,
    )


class RepositorioAliasPG:
    def __init__(self, sesion: AsyncSession):
        self.s = sesion

    async def buscar(self, normalizado: str, tipo: TipoObra | None, limite: int):
        sim = func.similarity(m.Alias.titulo_normalizado, normalizado).label("sim")
        q = (
            select(m.Obra, m.Alias.titulo, sim)
            .join(m.Alias, m.Alias.obra_id == m.Obra.id)
            .where(sim >= UMBRAL_TRGM)
            .order_by(sim.desc())
            .limit(limite * 4)
        )
        if tipo:
            q = q.where(m.Obra.tipo == tipo.value)
        vistos: set[int] = set()
        res: list[tuple[ResultadoBusqueda, str]] = []
        for obra, alias, _ in (await self.s.execute(q)).all():
            if obra.id in vistos:
                continue
            vistos.add(obra.id)
            res.append((_resumen(obra), alias))
            if len(res) >= limite:
                break
        return res

    async def ids_en_biblioteca(self, claves: Iterable[tuple[TipoObra, int]]):
        claves = [(t.value, i) for t, i in claves]
        if not claves:
            return set()
        q = select(m.Obra.tipo, m.Obra.tmdb_id).where(tuple_(m.Obra.tipo, m.Obra.tmdb_id).in_(claves))
        return {(TipoObra(t), i) for t, i in (await self.s.execute(q)).all()}


async def guardar_obra(s: AsyncSession, fila: m.Obra, obra: Obra) -> None:
    """Actualiza la fila `fila` (ya existente) con la ficha TMDB `obra`."""
    fila.titulo = obra.titulo
    fila.titulo_original = obra.titulo_original
    fila.anio = obra.anio
    fila.estado_tmdb = obra.estado
    fila.resumen = obra.sinopsis
    fila.poster = obra.poster
    fila.fondo = obra.fondo
    fila.idioma_original = obra.idioma_original
    fila.ids_externos = obra.ids.model_dump(exclude_none=True)
    fila.actualizado_tmdb = datetime.now(timezone.utc)

    # Alias TMDB: se reemplazan; los manuales se conservan.
    await s.execute(delete(m.Alias).where(m.Alias.obra_id == fila.id, m.Alias.origen != OrigenAlias.MANUAL.value))
    manuales = set((await s.execute(
        select(m.Alias.titulo_normalizado).where(m.Alias.obra_id == fila.id))).scalars())
    for a in obra.alias:
        if a.normalizado not in manuales:
            s.add(m.Alias(obra_id=fila.id, titulo=a.titulo, titulo_normalizado=a.normalizado,
                          idioma=a.idioma, origen=a.origen.value))


async def guardar_temporada(
    s: AsyncSession, fila_obra: m.Obra, temporada: Temporada, absolutos: dict[tuple[int, int], int] | None = None,
) -> None:
    """Upsert de temporada y episodios conservando `vigilada`/`vigilado`."""
    fila_t = (await s.execute(select(m.Temporada).where(
        m.Temporada.obra_id == fila_obra.id, m.Temporada.numero == temporada.numero))).scalar_one_or_none()
    if fila_t is None:
        # Especiales (temporada 0) no vigilados por defecto.
        fila_t = m.Temporada(obra_id=fila_obra.id, numero=temporada.numero,
                             vigilada=bool(fila_obra.vigilada) and temporada.numero > 0)
        s.add(fila_t)
        await s.flush()
    fila_t.nombre = temporada.nombre
    fila_t.fecha_emision = temporada.fecha_emision

    existentes = {e.numero: e for e in (await s.execute(
        select(m.Episodio).where(m.Episodio.temporada_id == fila_t.id))).scalars()}
    for ep in temporada.episodios:
        fila_e = existentes.get(ep.numero)
        if fila_e is None:
            fila_e = m.Episodio(temporada_id=fila_t.id, obra_id=fila_obra.id, numero=ep.numero,
                                vigilado=bool(fila_t.vigilada))
            s.add(fila_e)
        fila_e.titulo = ep.titulo
        fila_e.fecha_emision = ep.fecha_emision
        if absolutos is not None:
            fila_e.numero_absoluto = absolutos.get((ep.temporada, ep.numero))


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
