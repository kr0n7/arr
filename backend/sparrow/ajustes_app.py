"""Lectura de ajustes de sistema.ajuste con valor por defecto."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow.models import Ajuste

DEFECTOS: dict[str, Any] = {
    # User-Agent del perfil «automatismo»: el de Prowlarr 3.1 en Alpine (formato de UserAgentBuilder.cs).
    # Cámbialo para que coincida con la versión que usabas antes.
    "indexadores.prowlarr_user_agent": "Prowlarr/3.1.0.5799 (alpine 3.24.4)",
    "descargas.quitar_tras_seed": True,
    "seed.regla": {"ratio_minimo": 1.0, "segundos_minimos": 345600, "basta_una": True},
    # Carpetas de la biblioteca, tal como las ve el contenedor. anime_pelicula/anime_serie son
    # opcionales: si existen, la animación japonesa va ahí en vez de a pelicula/serie.
    # Las carpetas de descarga y sus etiquetas van en cada cliente (descargas.cliente.ajustes).
    "importacion.raices": {"pelicula": "/media/peliculas", "serie": "/media/series"},
    "importacion.formatos": None,  # None = FORMATOS_DEFECTO; la migración pone los de Sonarr/Radarr
    # None = no se avisa a Plex (detecta los cambios solo). Para avisar:
    # {"url": "http://plex:32400", "secciones": {"pelicula": 1, "serie": 2},
    #  "rutas": {"local": "/media", "remota": "/data"}}  (Plex ve /data donde Sparrow ve /media)
    "plex": None,
    # YIFY no existe en subliminal 2.8; subtitulamos cubre series en castellano.
    # Podnapisi queda fuera: su dominio dejó de resolver (fuera de servicio).
    "subtitulos.proveedores": ["opensubtitlescom", "subtitulamos", "gestdown"],
    # Avisos al móvil vía Home Assistant cuando una petición se completa.
    # La URL es la de HA tal como se ve desde dentro del contenedor.
    "avisos.ha_activo": True,
    "avisos.ha_url": "http://192.168.1.100:8123",
    "decision.duracion_defecto_min": {"pelicula": 120, "episodio": 45},
}


async def leer(s: AsyncSession, clave: str) -> Any:
    v = (await s.execute(select(Ajuste.valor).where(Ajuste.clave == clave))).scalar_one_or_none()
    return DEFECTOS.get(clave) if v is None else v
