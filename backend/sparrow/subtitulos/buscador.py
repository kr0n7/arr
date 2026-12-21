"""Búsqueda y descarga de subtítulos con proveedores y presupuesto.

Proveedores: OpenSubtitles.com (20 descargas/día de la cuenta), Subtitulamos
(series en castellano) y Gestdown. Podnapisi está fuera de servicio (su
dominio dejó de resolver) y YIFY, que citaba el plan, no existe en
subliminal 2.8. `ProveedorSubliminal` usa subliminal (el núcleo de Bazarr),
importado solo al usarse; los tests usan proveedores falsos.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Awaitable, Callable, Protocol

log = logging.getLogger(__name__)

ESPERAS = [timedelta(hours=6), timedelta(hours=12), timedelta(days=1), timedelta(days=2),
           timedelta(days=4), timedelta(days=7)]
LIMITES_DIARIOS = {"opensubtitlescom": 20}

# Catálogo de proveedores conocidos (los que trae subliminal y usa la app).
# `requiere_cuenta`: sin credenciales en el fichero de secretos, el proveedor
# se salta al buscar (OpenSubtitles.com es el único así).
PROVEEDORES: dict[str, dict] = {
    "opensubtitlescom": {
        "nombre": "OpenSubtitles.com",
        "descripcion": "La fuente más amplia, para películas y series. Necesita una cuenta "
                       "(gratuita) guardada en el fichero de secretos del contenedor.",
        "requiere_cuenta": True,
    },
    "subtitulamos": {
        "nombre": "Subtitulamos",
        "descripcion": "Series en castellano. Sin cuenta.",
        "requiere_cuenta": False,
    },
    "gestdown": {
        "nombre": "Gestdown",
        "descripcion": "Series recientes a través de la API de Addic7ed. Sin cuenta.",
        "requiere_cuenta": False,
    },
    "podnapisi": {
        "nombre": "Podnapisi",
        "descripcion": "Base comunitaria amplia, películas y series. Sin cuenta. "
                       "Fuera de servicio: su dominio dejó de resolver en 2026 y "
                       "subliminal ya no puede usarlo; queda fuera de los activos.",
        "requiere_cuenta": False,
        "fuera_de_servicio": True,
    },
}


@dataclass
class Candidato:
    proveedor: str
    idioma: str
    puntuacion: int
    id: str
    hash_coincide: bool = False


class Proveedor(Protocol):
    nombre: str

    async def buscar(self, video: Path, titulo: str, anio: int | None, temporada: int | None,
                     episodio: int | None, idioma: str) -> list[Candidato]: ...

    async def descargar(self, candidato: Candidato) -> bytes: ...


ContarDescargas = Callable[[str, datetime], Awaitable[int]]  # proveedor, desde -> nº


def proxima_espera(intentos: int) -> timedelta:
    return ESPERAS[min(intentos, len(ESPERAS) - 1)]


def ruta_subtitulo(video: Path, idioma: str, ext: str = ".srt") -> Path:
    return video.with_name(f"{video.stem}.{idioma}{ext}")


async def buscar_y_guardar(
    video: Path,
    titulo: str,
    anio: int | None,
    temporada: int | None,
    episodio: int | None,
    proveedores: list[Proveedor],
    contar: ContarDescargas,
    ahora: datetime,
    idioma: str = "es",
    puntuacion_minima: int = 0,
    fallos: list[str] | None = None,
) -> tuple[Path, Candidato] | None:
    """Busca el mejor candidato entre los proveedores y lo guarda junto al vídeo.

    Un proveedor caído no para a los demás, pero ya no falla en silencio: cada
    fallo (búsqueda, descarga o descarga vacía) se registra en el log y, si se
    pasa `fallos`, se añade como «proveedor (fase): error» para que el trabajo
    pueda dejarlo en un evento.
    """
    candidatos: list[tuple[Candidato, Proveedor]] = []
    for prov in proveedores:
        limite = LIMITES_DIARIOS.get(prov.nombre)
        if limite is not None and await contar(prov.nombre, ahora - timedelta(days=1)) >= limite:
            continue
        try:
            for c in await prov.buscar(video, titulo, anio, temporada, episodio, idioma):
                if c.puntuacion >= puntuacion_minima:
                    candidatos.append((c, prov))
        except Exception as e:  # un proveedor caído no para a los demás
            log.warning("subtítulos: %s falló al buscar %s: %r", prov.nombre, video.name, e)
            if fallos is not None:
                fallos.append(f"{prov.nombre} (búsqueda): {e.__class__.__name__}: {e}")
            continue
    candidatos.sort(key=lambda cp: (cp[0].hash_coincide, cp[0].puntuacion), reverse=True)
    for c, prov in candidatos:
        try:
            datos = await prov.descargar(c)
        except Exception as e:
            log.warning("subtítulos: %s falló al descargar para %s: %r", prov.nombre, video.name, e)
            if fallos is not None:
                fallos.append(f"{prov.nombre} (descarga): {e.__class__.__name__}: {e}")
            continue
        if not datos:
            log.warning("subtítulos: %s devolvió una descarga vacía para %s", prov.nombre, video.name)
            if fallos is not None:
                fallos.append(f"{prov.nombre} (descarga vacía)")
            continue
        destino = ruta_subtitulo(video, idioma)
        destino.write_bytes(datos)
        return destino, c
    return None


_region_lock = threading.Lock()
_region_configurada = False


def configurar_region() -> None:
    """Configura la caché (dogpile) de subliminal, una sola vez en el proceso.

    subliminal 2.8 exige que la aplicación configure `subliminal.region`
    (Bazarr lo hace; sin eso la región queda sin configurar): las descargas
    de OpenSubtitles devuelven vacío (RegionNotConfigured, tragada por
    subliminal) y Subtitulamos muere al buscar. Backend dbm bajo el
    directorio de datos de la app, para que la caché sobreviva a reinicios.
    """
    global _region_configurada
    if _region_configurada:
        return
    with _region_lock:
        if _region_configurada:
            return
        import subliminal  # noqa: PLC0415

        if not subliminal.region.is_configured:
            from sparrow.config import ajustes  # noqa: PLC0415

            # Subdirectorio propio: la raíz de datos no es escribible por el
            # usuario de la app; init-datos crea datos/subliminal a su nombre.
            destino = Path(ajustes().datos) / "subliminal" / "cache.dbm"
            destino.parent.mkdir(parents=True, exist_ok=True)
            subliminal.region.configure("dogpile.cache.dbm", arguments={"filename": str(destino)})
        _region_configurada = True


class ProveedorSubliminal:
    """Adaptador a subliminal. Credenciales
    de OpenSubtitles.com en secretos ([opensubtitles] usuario, password)."""

    def __init__(self, nombre: str, config: dict | None = None) -> None:
        self.nombre = nombre
        self.config = config or {}
        self._subs: dict[str, object] = {}

    def _pool(self):
        import subliminal  # noqa: PLC0415

        configurar_region()
        return subliminal.ProviderPool(providers=[self.nombre],
                                       provider_configs={self.nombre: self.config})

    async def buscar(self, video, titulo, anio, temporada, episodio, idioma):
        import asyncio

        from babelfish import Language  # dependencia de subliminal
        import subliminal

        def _sync():
            v = subliminal.scan_video(str(video))
            with self._pool() as pool:
                subs = pool.list_subtitles(v, {Language.fromietf(idioma)})
                res = []
                for s in subs:
                    self._subs[s.id] = (s, v)
                    p = subliminal.compute_score(s, v)
                    res.append(Candidato(self.nombre, idioma, p, s.id,
                                         "hash" in s.get_matches(v)))
                return res

        return await asyncio.to_thread(_sync)

    async def descargar(self, candidato):
        import asyncio

        def _sync():
            s, _v = self._subs[candidato.id]
            with self._pool() as pool:
                pool.download_subtitle(s)
            return s.content or b""

        return await asyncio.to_thread(_sync)
