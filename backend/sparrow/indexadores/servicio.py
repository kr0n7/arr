"""Puente entre las tablas del núcleo y los adaptadores."""
from __future__ import annotations

from functools import partial

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow import ajustes_app
from sparrow.config import ajustes
from sparrow.models import Indexador
from sparrow.secretos import secreto

from .base import Adaptador
from .fabrica import crear_adaptador
from .gobernador import reservar
from .modelos import ConfigIndexador, PerfilHuella
from .sesiones import SesionesEnFichero

# Los tests sustituyen esto por un MockTransport.
TRANSPORTE: httpx.AsyncBaseTransport | None = None


def config_desde_fila(idx: Indexador) -> ConfigIndexador:
    secretos: dict = {}
    if idx.secreto_ref:
        try:
            valor = secreto(idx.secreto_ref)
            secretos = {k: str(v) for k, v in valor.items()} if isinstance(valor, dict) else {}
        except KeyError:
            secretos = {}
    return ConfigIndexador(
        id=idx.id, nombre=idx.nombre, tipo=idx.tipo, url_base=idx.url_base,
        perfil=PerfilHuella(idx.perfil_huella), ajustes=dict(idx.ajustes or {}),
        cabeceras=dict(idx.cabeceras or {}), secretos=secretos,
    )


async def adaptador(s: AsyncSession, idx: Indexador) -> Adaptador:
    ua = await ajustes_app.leer(s, "indexadores.prowlarr_user_agent")
    sesiones = SesionesEnFichero(f"{ajustes().datos}/sesiones")
    return crear_adaptador(config_desde_fila(idx), partial(reservar, s), sesiones, ua, TRANSPORTE)


async def activos(s: AsyncSession) -> list[Indexador]:
    q = select(Indexador).where(Indexador.activo.is_(True)).order_by(Indexador.prioridad, Indexador.id)
    return list((await s.execute(q)).scalars().all())
