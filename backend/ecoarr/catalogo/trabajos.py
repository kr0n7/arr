"""Trabajos de cola del catálogo (docs/API.md §5)."""

from __future__ import annotations

import asyncio

from sqlalchemy import select

from ecoarr.jobs import Contexto, ErrorDefinitivo, trabajo
from ecoarr.models import catalogo as m

from .modelos import TipoObra
from .numeracion import absolutos_desde_grupo, absolutos_secuenciales
from .repositorio import guardar_obra, guardar_temporada
from .tmdb import NoEncontrado
from .dependencias import catalogo_global


@trabajo("catalogo.actualizar_obra")
async def actualizar_obra(ctx: Contexto, payload: dict) -> dict | None:
    """Refresca ficha, alias, temporadas y episodios de una obra desde TMDB.

    orden_episodios: `emision` (por defecto), `absoluto` (secuencial sobre la
    emisión, o el episode group absoluto de TMDB si existe) o `grupo:<id>`.
    """
    obra_id = payload.get("obra_id")
    if not obra_id:
        raise ErrorDefinitivo("payload sin obra_id")
    cat = catalogo_global()
    async with ctx.sesion() as s:
        fila = (await s.execute(select(m.Obra).where(m.Obra.id == obra_id))).scalar_one_or_none()
        if fila is None:
            raise ErrorDefinitivo(f"obra {obra_id} no existe")
        tipo = TipoObra(fila.tipo)
        try:
            obra = await cat.obra(tipo, fila.tmdb_id)
        except NoEncontrado as e:
            raise ErrorDefinitivo(f"TMDB no tiene {tipo.value} {fila.tmdb_id}") from e
        await guardar_obra(s, fila, obra)
        n_eps = 0
        if tipo == TipoObra.SERIE:
            temporadas = await asyncio.gather(*(cat.temporada(fila.tmdb_id, t.numero) for t in obra.temporadas))
            orden = fila.orden_episodios or "emision"
            absolutos = None
            if orden.startswith("grupo:"):
                absolutos = absolutos_desde_grupo(await cat.episodios_por_grupo(orden[6:]), list(temporadas))
            elif orden == "absoluto":
                grupo = next((g for g in obra.grupos_episodios if g.tipo == 2), None)
                absolutos = (absolutos_desde_grupo(await cat.episodios_por_grupo(grupo.id), list(temporadas))
                             if grupo else absolutos_secuenciales(list(temporadas)))
            for t in temporadas:
                await guardar_temporada(s, fila, t, absolutos)
                n_eps += len(t.episodios)
        await s.commit()
    return {"ok": True, "alias": len(obra.alias), "temporadas": len(obra.temporadas), "episodios": n_eps}
