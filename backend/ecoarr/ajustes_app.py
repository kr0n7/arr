"""Lectura de ajustes de sistema.ajuste con valor por defecto."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ecoarr.models import Ajuste

DEFECTOS: dict[str, Any] = {
    # Huella de Prowlarr: se rellena con la captura de la fase 0, nunca a ojo.
    "indexadores.prowlarr_user_agent": None,
    "descargas.carpeta": "/volume1/plex/downloads",
    "descargas.mapeo_rutas": {"remota": "/volume1/plex", "local": "/volume1/plex"},
    "descargas.quitar_tras_seed": True,
    "seed.regla": {"ratio_minimo": 1.0, "segundos_minimos": 345600, "basta_una": True},
    "importacion.raices": {"pelicula": "/volume1/plex/Peliculas", "serie": "/volume1/plex/Series"},
    "importacion.formatos": None,  # None = FORMATOS_DEFECTO; la migración pone los de Sonarr/Radarr
    "plex": None,  # {"url": "http://...:32400", "secciones": {"pelicula": 1, "serie": 2}}
    # YIFY no existe en subliminal 2.8; subtitulamos cubre series en castellano.
    "subtitulos.proveedores": ["opensubtitlescom", "subtitulamos", "gestdown", "podnapisi"],
    "decision.duracion_defecto_min": {"pelicula": 120, "episodio": 45},
}


async def leer(s: AsyncSession, clave: str) -> Any:
    v = (await s.execute(select(Ajuste.valor).where(Ajuste.clave == clave))).scalar_one_or_none()
    return DEFECTOS.get(clave) if v is None else v
