"""Trabajos de cola del módulo de indexadores (API.md §5)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from sparrow import eventos
from sparrow.jobs import Contexto, ErrorDefinitivo, Reprogramar, periodico, trabajo
from sparrow.models import Indexador, Obra, Peticion

from . import servicio
from .base import ErrorIndexador
from .gobernador import PresupuestoAgotado
from .huella import HuellaIncompleta
from .modelos import Origen
from .motor import procesar_obra


@trabajo("peticiones.procesar")
async def procesar(ctx: Contexto, payload: dict) -> dict | None:
    async with ctx.sesion() as s:
        p = await s.get(Peticion, int(payload["peticion_id"]))
        if p is None:
            raise ErrorDefinitivo("la petición no existe")
        if p.estado not in ("aprobada", "buscando", "descargando"):
            return {"omitida": p.estado}
        obra = (await s.execute(
            select(Obra).options(selectinload(Obra.alias)).where(Obra.id == p.obra_id)
        )).scalar_one()
        p.estado = "buscando" if p.estado == "aprobada" else p.estado
        await s.commit()

        r = await procesar_obra(s, obra, [t.numero for t in p.temporadas] or None, Origen.PETICION,
                                episodios={(e.temporada, e.numero) for e in p.episodios} or None)
        if r["enviadas"]:
            p.estado = "descargando"
            p.motivo = None
        elif r["agotados"] and not r["sin_resultado"]:
            await s.commit()
            raise PresupuestoAgotado(None, r["libre_desde"], "; ".join(r["agotados"]))
        elif p.estado == "buscando":
            p.motivo = "Sin releases válidos por ahora; queda vigilada"
        eventos.registrar(s, "peticion_procesada", f"Petición {p.id}: {r['enviadas']} enviadas",
                          obra_id=obra.id, **{k: v for k, v in r.items() if k != "libre_desde"})
        await s.commit()
        r["libre_desde"] = r["libre_desde"].isoformat() if r["libre_desde"] else None
        return r


@trabajo("indexadores.probar", max_intentos=1)
async def probar(ctx: Contexto, payload: dict) -> dict | None:
    async with ctx.sesion() as s:
        idx = await s.get(Indexador, int(payload["indexador_id"]))
        if idx is None:
            raise ErrorDefinitivo("el indexador no existe")
        try:
            ad = await servicio.adaptador(s, idx)
        except (HuellaIncompleta, ValueError) as e:
            raise ErrorDefinitivo(str(e)) from e
        try:
            resumen = await ad.probar()
        except ErrorIndexador as e:
            eventos.registrar(s, "indexador_prueba", f"{idx.nombre}: {e}", nivel="error")
            await s.commit()
            raise ErrorDefinitivo(str(e)) from e
        finally:
            await ad.cliente.cerrar()
        eventos.registrar(s, "indexador_prueba", f"{idx.nombre}: {resumen}")
        await s.commit()
        return {"ok": True, "resumen": resumen}


@trabajo("indexadores.buscar_obra")
async def buscar_obra(ctx: Contexto, payload: dict) -> dict | None:
    """Búsqueda manual de una obra vigilada (desde la web o el planificador)."""
    async with ctx.sesion() as s:
        obra = (await s.execute(
            select(Obra).options(selectinload(Obra.alias)).where(Obra.id == int(payload["obra_id"]))
        )).scalar_one_or_none()
        if obra is None:
            raise ErrorDefinitivo("la obra no existe")
        r = await procesar_obra(s, obra, payload.get("temporadas"), Origen.MANUAL)
        await s.commit()
        if r["agotados"] and not r["enviadas"] and r["libre_desde"]:
            raise Reprogramar(r["libre_desde"], "; ".join(r["agotados"]))
        r["libre_desde"] = r["libre_desde"].isoformat() if r["libre_desde"] else None
        return r



@periodico("indexadores.rss", cada_segundos=1800)
async def rss(ctx: Contexto, payload: dict) -> dict | None:
    """Lo último de cada indexador con RSS (perfil automatismo, como Prowlarr cada 30 min).
    Los indexadores con RSS desactivado en su plantilla o perfil identificado/usuario no se tocan."""
    from .rss import ronda

    async with ctx.sesion() as s:
        r = await ronda(s)
        await s.commit()
        return r
