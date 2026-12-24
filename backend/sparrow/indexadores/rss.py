"""Ronda de RSS: lo último publicado contra las peticiones que siguen buscando."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from sparrow import eventos
from sparrow.catalogo import emparejar, parsear_release
from sparrow.decision.seleccion import Objetivo, elegir
from sparrow.models import Obra, Peticion, Perfil

from . import servicio
from .base import ErrorIndexador
from .gobernador import PresupuestoAgotado
from .huella import HuellaIncompleta
from .modelos import Origen, PerfilHuella
from .numeracion_obra import numeracion_de
from .motor import (
    Buscador, Resultado, episodios_pendientes, evaluar_todos, grab, guardar_releases,
    perfil_decision, prioridades_de, vista_obra,
)


def usa_rss(idx, ad) -> bool:
    return (
        ad.admite_rss
        and idx.perfil_huella == PerfilHuella.AUTOMATISMO.value
        and (idx.ajustes or {}).get("rss", True)
    )


async def ronda(s) -> dict:
    peticiones = (await s.execute(
        select(Peticion).where(Peticion.estado.in_(("buscando", "descargando")))
    )).scalars().all()
    if not peticiones:
        return {"omitida": "sin peticiones pendientes"}  # ni una consulta si no hace falta
    obras = (await s.execute(
        select(Obra).options(selectinload(Obra.alias)).where(Obra.id.in_({p.obra_id for p in peticiones}))
    )).scalars().all()

    buscador = Buscador(s, Origen.RSS)
    resultados: list[Resultado] = []
    try:
        for idx in await servicio.activos(s):
            try:
                ad = await buscador.adaptador(idx)
                if not usa_rss(idx, ad):
                    continue
                resultados += [Resultado(idx, r) for r in await ad.rss()]
            except PresupuestoAgotado:
                continue
            except (ErrorIndexador, HuellaIncompleta) as e:
                eventos.registrar(s, "indexador_error", f"RSS {idx.nombre}: {e}", nivel="aviso")

        enviadas = 0
        duracion = {"pelicula": 120, "episodio": 45}
        for obra in obras:
            vista = vista_obra(obra)
            propios = [r for r in resultados if emparejar(parsear_release(r.release.titulo), vista).coincide]
            if not propios:
                continue
            perfil = perfil_decision(await s.get(Perfil, obra.perfil_id) if obra.perfil_id else None, obra.tipo)
            num = None
            if obra.tipo == "pelicula":
                objetivos = [(Objetivo("pelicula", anio=obra.anio, duracion_minutos=duracion["pelicula"]), None)]
            else:
                objetivos = []
                # Releases en numeración oficial («S03E06») → TMDB con el mapa de la obra.
                num = await numeracion_de(s, obra)
                temporadas = {t for r in propios for t in num.a_tmdb(parsear_release(r.release.titulo)).temporadas
                              if t >= 0}
                for t in temporadas:
                    for ep in await episodios_pendientes(s, obra, t):
                        objetivos.append((Objetivo("serie", temporada=t, episodios=[ep.numero],
                                                   duracion_minutos=duracion["episodio"]), ep.id))
            for obj, ep_id in objetivos:
                evs = evaluar_todos(propios, obra, obj, perfil, num)
                mejor = elegir([ev for _, ev, _ in evs], prioridades_de(evs))
                if not mejor:
                    continue
                r, ev, parseo = next(x for x in evs if x[1] is mejor)
                filas = await guardar_releases(s, obra, [(r, ev, parseo)], ep_id)
                try:
                    if await grab(s, buscador, r, obra, filas.get(id(ev)), ep_id):
                        enviadas += 1
                        for p in peticiones:
                            if p.obra_id == obra.id and p.estado == "buscando":
                                p.estado = "descargando"
                except PresupuestoAgotado:
                    break
    finally:
        await buscador.cerrar()
    return {"releases": len(resultados), "enviadas": enviadas}
