"""Trabajos propios del núcleo."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete

from sparrow.jobs.cola import Contexto
from sparrow.jobs.registro import periodico
from sparrow.models import IntentoLogin, Llamada, Sesion, Trabajo


@periodico("sistema.limpieza", cada_segundos=6 * 3600)
async def limpieza(ctx: Contexto, payload: dict) -> dict:
    ahora = datetime.now(UTC)
    async with ctx.sesion() as s:
        r = {
            "sesiones": (await s.execute(delete(Sesion).where(Sesion.caduca < ahora))).rowcount,
            "intentos_login": (
                await s.execute(delete(IntentoLogin).where(IntentoLogin.fecha < ahora - timedelta(days=7)))
            ).rowcount,
            "llamadas": (await s.execute(delete(Llamada).where(Llamada.fecha < ahora - timedelta(days=90)))).rowcount,
            "trabajos": (
                await s.execute(
                    delete(Trabajo).where(
                        Trabajo.estado.in_(("hecho", "fallido", "cancelado")),
                        Trabajo.terminado < ahora - timedelta(days=30),
                    )
                )
            ).rowcount,
        }
        await s.commit()
    return r
