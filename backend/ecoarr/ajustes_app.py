"""Lectura de ajustes de sistema.ajuste con valor por defecto."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ecoarr.models import Ajuste

DEFECTOS: dict[str, Any] = {
    # User-Agent de Prowlarr 3.1.0.5799 sobre alpine 3.24.4 (imagen linuxserver), con el
    # formato de UserAgentBuilder.cs. Cámbialo para igualar el de tu Prowlarr.
    "indexadores.prowlarr_user_agent": "Prowlarr/3.1.0.5799 (alpine 3.24.4)",
    "descargas.carpeta": "/volume1/plex/downloads",
    # Categorías de Transmission que usan hoy Radarr y Sonarr (subcarpeta + etiqueta).
    "descargas.categorias": {
        "pelicula": {"etiqueta": "radarr", "carpeta": "/volume1/plex/downloads/radarr"},
        "serie": {"etiqueta": "sonarr", "carpeta": "/volume1/plex/downloads/sonarr"},
    },
    "descargas.mapeo_rutas": {"remota": "/volume1/plex", "local": "/volume1/plex"},
    "descargas.quitar_tras_seed": True,
    "seed.regla": {"ratio_minimo": 1.0, "segundos_minimos": 345600, "basta_una": True},
    "importacion.raices": {"pelicula": "/volume1/plex/Peliculas", "serie": "/volume1/plex/Series"},
    "importacion.formatos": None,  # None = FORMATOS_DEFECTO; la migración pone los de Sonarr/Radarr
    # None = no se avisa a Plex (detecta los cambios solo). Para avisar:
    # {"url": "http://...:32400", "secciones": {"pelicula": 1, "serie": 2},
    #  "rutas": {"local": "/volume1/plex", "remota": "/data"}}  (Plex ve /data, Eco ARR /volume1/plex)
    "plex": None,
    # YIFY no existe en subliminal 2.8; subtitulamos cubre series en castellano.
    "subtitulos.proveedores": ["opensubtitlescom", "subtitulamos", "gestdown", "podnapisi"],
    "decision.duracion_defecto_min": {"pelicula": 120, "episodio": 45},
}


async def leer(s: AsyncSession, clave: str) -> Any:
    v = (await s.execute(select(Ajuste.valor).where(Ajuste.clave == clave))).scalar_one_or_none()
    return DEFECTOS.get(clave) if v is None else v
