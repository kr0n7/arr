"""Trabajos de cola del catálogo (docs/API.md §5)."""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select

from sparrow.jobs import Contexto, ErrorDefinitivo, periodico, trabajo
from sparrow.models import catalogo as m

from . import dependencias
from .anilist import resolver as resolver_anilist, titulos_de as titulos_anilist
from .modelos import Obra, OrigenAlias, Temporada, TipoObra
from .normalizar import normalizar
from .numeracion import MapaTemporadas, absolutos_desde_grupo, absolutos_secuenciales, elegir_grupo_tracker
from .repositorio import guardar_obra, guardar_temporada
from .servicio import Catalogo
from .tmdb import ErrorTMDB, NoEncontrado

log = logging.getLogger(__name__)


async def calcular_mapa(cat: Catalogo, obra: Obra, temporadas: list[Temporada]) -> MapaTemporadas | None:
    """Temporadas oficiales: TVDB (si hay clave y tvdb_id) → grupo «Seasons» de
    TMDB → nada. Devuelve None si coincide con TMDB (no hace falta mapa)."""
    absolutos = absolutos_secuenciales(temporadas)
    por_temporada = {t.numero: len(t.episodios) for t in temporadas}
    mapa = None
    tvdb = dependencias.cliente_tvdb()
    if tvdb and obra.ids.tvdb:
        try:
            mapa = MapaTemporadas.desde_tvdb(await tvdb.episodios_oficiales(obra.ids.tvdb), len(absolutos))
        except (ErrorTMDB, ValueError) as e:
            log.warning("TVDB %s: %s", obra.ids.tvdb, e)
    if mapa is None and (grupo := elegir_grupo_tracker(obra.grupos_episodios)):
        try:
            mapa = MapaTemporadas.desde_grupo(await cat.episodios_por_grupo(grupo.id), grupo.id, absolutos)
        except ValueError as e:
            log.warning("grupo TMDB %s: %s", grupo.id, e)
    if mapa is None or not mapa.tramos or mapa.es_trivial(por_temporada):
        return None
    return mapa


@trabajo("catalogo.actualizar_obra")
async def actualizar_obra(ctx: Contexto, payload: dict) -> dict | None:
    """Refresca ficha, alias, temporadas, episodios y mapa de temporadas oficiales.

    orden_episodios: `emision` (por defecto), `absoluto` (episode group absoluto
    de TMDB si existe, si no secuencial) o `grupo:<id>`. El absoluto se rellena
    siempre en series (lo usan los releases de anime y el mapa).
    Un mapa con origen `manual` nunca se sobrescribe.
    """
    obra_id = payload.get("obra_id")
    if not obra_id:
        raise ErrorDefinitivo("payload sin obra_id")
    cat = dependencias.catalogo_global()
    async with ctx.sesion() as s:
        fila = (await s.execute(select(m.Obra).where(m.Obra.id == obra_id))).scalar_one_or_none()
        if fila is None:
            raise ErrorDefinitivo(f"obra {obra_id} no existe")
        try:
            res = await sincronizar_obra(s, cat, fila)
        except NoEncontrado as e:
            raise ErrorDefinitivo(f"TMDB no tiene {fila.tipo} {fila.tmdb_id}") from e
        await s.commit()
    return res


async def aplicar_anilist(s, fila: m.Obra, obra: Obra) -> None:
    """AniList manda sobre la regla de géneros cuando conoce la obra.

    Solo se consulta para candidatas (idioma japonés o ya marcadas por la
    regla): si hay coincidencia clara se confirma el anime, se guarda el
    id de AniList en ids_externos y sus títulos (romaji, inglés,
    sinónimos) entran como alias alternativos. Sin coincidencia clara no
    se toca nada, y un fallo de AniList nunca rompe la sincronización."""
    if obra.idioma_original != "ja" and not obra.anime:
        return
    titulos = [obra.titulo_original, obra.titulo] + [a.titulo for a in obra.alias]
    try:
        media = await resolver_anilist(
            dependencias.cliente_anilist(), titulos=titulos, tipo=TipoObra(fila.tipo),
            anio=obra.anio, anilist_id=(fila.ids_externos or {}).get("anilist"))
    except Exception as e:  # noqa: BLE001 - AniList es un extra, nunca un bloqueo
        log.warning("AniList %s: %s", fila.tmdb_id, e)
        return
    if media is None:
        return
    fila.anime = True
    ids = dict(fila.ids_externos or {})
    ids["anilist"] = media["id"]
    fila.ids_externos = ids
    existentes = set((await s.execute(
        select(m.Alias.titulo_normalizado).where(m.Alias.obra_id == fila.id))).scalars())
    for titulo in titulos_anilist(media):
        n = normalizar(titulo)
        if n and n not in existentes:
            s.add(m.Alias(obra_id=fila.id, titulo=titulo, titulo_normalizado=n,
                          idioma=None, origen=OrigenAlias.ALTERNATIVO.value))
            existentes.add(n)


async def sincronizar_obra(s, cat: Catalogo, fila: m.Obra) -> dict:
    """Ficha, alias, temporadas, episodios y mapa desde TMDB sobre `fila` (sin commit).
    Lanza NoEncontrado si TMDB no tiene la obra. Lo usan el trabajo y el importador."""
    tipo = TipoObra(fila.tipo)
    obra = await cat.obra(tipo, fila.tmdb_id)
    await guardar_obra(s, fila, obra)
    await aplicar_anilist(s, fila, obra)
    n_eps, origen_mapa = 0, None
    if tipo == TipoObra.SERIE:
        temporadas = list(await asyncio.gather(*(cat.temporada(fila.tmdb_id, t.numero) for t in obra.temporadas)))
        orden = fila.orden_episodios or "emision"
        if orden.startswith("grupo:"):
            absolutos = absolutos_desde_grupo(await cat.episodios_por_grupo(orden[6:]), temporadas)
        elif orden == "absoluto" and (g := next((g for g in obra.grupos_episodios if g.tipo == 2), None)):
            absolutos = absolutos_desde_grupo(await cat.episodios_por_grupo(g.id), temporadas)
        else:
            absolutos = absolutos_secuenciales(temporadas)
        for t in temporadas:
            await guardar_temporada(s, fila, t, absolutos)
            n_eps += len(t.episodios)
        actual = fila.mapa_temporadas or {}
        if actual.get("origen") != "manual":
            mapa = await calcular_mapa(cat, obra, temporadas)
            fila.mapa_temporadas = mapa.model_dump() if mapa else None
            origen_mapa = mapa.origen if mapa else None
        else:
            origen_mapa = "manual"
    return {"ok": True, "alias": len(obra.alias), "temporadas": len(obra.temporadas), "episodios": n_eps,
            "mapa": origen_mapa}


@periodico("catalogo.recomendaciones", cada_segundos=7 * 24 * 3600)
async def recomendaciones(ctx: Contexto, payload: dict) -> dict:
    """Refresco semanal de las estanterías de la portada: perfil de
    gustos desde la biblioteca y recomendaciones afines (ver
    catalogo/recomendaciones.py). La portada lee la instantánea de
    sistema.ajuste; también se encola a mano desde la API (admin)."""
    from .recomendaciones import generar_recomendaciones

    cat = dependencias.catalogo_global()
    async with ctx.sesion() as s:
        res = await generar_recomendaciones(s, cat)
        await s.commit()
    return res
