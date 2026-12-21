"""Cliente TMDB v3 asíncrono: es-ES por defecto, caché TTL y limitador.

Autenticación: token de lectura v4 (Authorization: Bearer). TMDB no
publica un límite duro, pero responde 429 por encima de ~50 peticiones/s;
aquí se limita a 20/s y 8 en paralelo, y se respeta Retry-After.
"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from typing import Any

import httpx

from sparrow.errores import ErrorServicioExterno

URL_BASE = "https://api.themoviedb.org/3"
URL_IMAGENES = "https://image.tmdb.org/t/p"


class ErrorTMDB(ErrorServicioExterno):
    def __init__(self, estado: int, mensaje: str):
        super().__init__(f"TMDB {estado}: {mensaje}")
        self.estado = estado


class NoEncontrado(ErrorTMDB):
    pass


class CacheTTL:
    """LRU en memoria con caducidad. Suficiente para un solo proceso."""

    def __init__(self, maximo: int = 2000):
        self._datos: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._maximo = maximo

    def get(self, clave: str) -> Any | None:
        item = self._datos.get(clave)
        if item is None:
            return None
        caduca, valor = item
        if caduca < time.monotonic():
            del self._datos[clave]
            return None
        self._datos.move_to_end(clave)
        return valor

    def set(self, clave: str, valor: Any, ttl: float) -> None:
        self._datos[clave] = (time.monotonic() + ttl, valor)
        self._datos.move_to_end(clave)
        while len(self._datos) > self._maximo:
            self._datos.popitem(last=False)


class Limitador:
    """Cubo de fichas: `por_segundo` peticiones/s con ráfaga igual."""

    def __init__(self, por_segundo: float = 20.0):
        self._capacidad = por_segundo
        self._fichas = por_segundo
        self._ritmo = por_segundo
        self._ultimo = time.monotonic()
        self._lock = asyncio.Lock()

    async def esperar(self) -> None:
        async with self._lock:
            while True:
                ahora = time.monotonic()
                self._fichas = min(self._capacidad, self._fichas + (ahora - self._ultimo) * self._ritmo)
                self._ultimo = ahora
                if self._fichas >= 1:
                    self._fichas -= 1
                    return
                await asyncio.sleep((1 - self._fichas) / self._ritmo)


# TTL por tipo de dato (segundos)
TTL_FICHA = 24 * 3600
TTL_LISTADO = 3600
TTL_BUSQUEDA = 6 * 3600


class ClienteTMDB:
    def __init__(
        self,
        token: str,
        idioma: str = "es-ES",
        region: str = "ES",
        cliente: httpx.AsyncClient | None = None,
        por_segundo: float = 20.0,
        concurrencia: int = 8,
        reintentos: int = 3,
        cache: CacheTTL | None = None,
    ):
        self.idioma = idioma
        self.region = region
        self._propio = cliente is None
        self._http = cliente or httpx.AsyncClient(base_url=URL_BASE, timeout=15.0)
        self._cabeceras = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        self._limitador = Limitador(por_segundo)
        self._semaforo = asyncio.Semaphore(concurrencia)
        self._reintentos = reintentos
        self.cache = cache or CacheTTL()

    async def cerrar(self) -> None:
        if self._propio:
            await self._http.aclose()

    async def __aenter__(self) -> ClienteTMDB:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.cerrar()

    async def get(self, ruta: str, ttl: float = TTL_FICHA, idioma: str | None = None, **params: Any) -> dict:
        params = {k: v for k, v in params.items() if v is not None}
        params.setdefault("language", idioma or self.idioma)
        clave = ruta + "?" + "&".join(f"{k}={params[k]}" for k in sorted(params))
        if (en_cache := self.cache.get(clave)) is not None:
            return en_cache
        datos = await self._pedir(ruta, params)
        self.cache.set(clave, datos, ttl)
        return datos

    async def _pedir(self, ruta: str, params: dict) -> dict:
        espera = 1.0
        for intento in range(self._reintentos + 1):
            await self._limitador.esperar()
            async with self._semaforo:
                try:
                    r = await self._http.get(ruta, params=params, headers=self._cabeceras)
                except httpx.TransportError as e:
                    if intento == self._reintentos:
                        raise ErrorTMDB(0, f"sin conexión: {e.__class__.__name__}") from e
                    await asyncio.sleep(espera)
                    espera *= 2
                    continue
            if r.status_code == 429 or r.status_code >= 500:
                if intento == self._reintentos:
                    raise ErrorTMDB(r.status_code, r.text[:200])
                retry = r.headers.get("Retry-After")
                await asyncio.sleep(float(retry) if retry and retry.isdigit() else espera)
                espera *= 2
                continue
            if r.status_code == 404:
                raise NoEncontrado(404, ruta)
            if r.status_code >= 400:
                raise ErrorTMDB(r.status_code, r.text[:200])
            return r.json()
        raise ErrorTMDB(0, "sin respuesta")  # pragma: no cover

    # --- Endpoints ---------------------------------------------------------

    async def buscar(self, tipo: str, texto: str, anio: int | None = None, pagina: int = 1) -> dict:
        """tipo: 'movie' | 'tv' | 'multi'."""
        params: dict[str, Any] = {"query": texto, "page": pagina, "include_adult": "false"}
        if tipo == "movie":
            params["year"] = anio
            params["region"] = self.region
        elif tipo == "tv":
            params["first_air_date_year"] = anio
        return await self.get(f"/search/{tipo}", ttl=TTL_BUSQUEDA, **params)

    async def pelicula(self, tmdb_id: int) -> dict:
        return await self.get(
            f"/movie/{tmdb_id}",
            append_to_response="alternative_titles,translations,external_ids,release_dates",
        )

    async def serie(self, tmdb_id: int) -> dict:
        return await self.get(
            f"/tv/{tmdb_id}",
            append_to_response="alternative_titles,translations,external_ids,episode_groups",
        )

    async def temporada(self, tmdb_id: int, numero: int) -> dict:
        return await self.get(f"/tv/{tmdb_id}/season/{numero}", ttl=TTL_LISTADO * 6)

    async def grupo_episodios(self, grupo_id: str) -> dict:
        return await self.get(f"/tv/episode_group/{grupo_id}")

    async def tendencias(self, tipo: str = "all", ventana: str = "week", pagina: int = 1) -> dict:
        return await self.get(f"/trending/{tipo}/{ventana}", ttl=TTL_LISTADO, page=pagina)

    async def listado(self, ruta: str, pagina: int = 1, **params: Any) -> dict:
        """now_playing, upcoming, popular, on_the_air, airing_today, discover..."""
        return await self.get(ruta, ttl=TTL_LISTADO, page=pagina, **params)

    async def buscar_externo(self, id_externo: str, fuente: str) -> dict:
        """fuente: 'imdb_id' | 'tvdb_id'. Para migrar desde Sonarr/Radarr."""
        return await self.get(f"/find/{id_externo}", external_source=fuente)

    async def afines(self, tipo: str, tmdb_id: int, relacion: str, pagina: int = 1) -> dict:
        """tipo: 'movie' | 'tv'; relacion: 'recommendations' | 'similar'."""
        return await self.get(f"/{tipo}/{tmdb_id}/{relacion}", ttl=TTL_LISTADO * 6, page=pagina)

    async def descubrir(self, tipo: str, pagina: int = 1, **params: Any) -> dict:
        """Discover con los filtros dados (géneros, votos, idioma, región...)."""
        return await self.get(f"/discover/{tipo}", ttl=TTL_LISTADO * 6, page=pagina, **params)


def _fecha_iso(valor: str | None):
    from datetime import date
    try:
        return date.fromisoformat(valor[:10]) if valor else None
    except ValueError:
        return None


def url_imagen(ruta: str | None, tamano: str = "w500") -> str | None:
    return f"{URL_IMAGENES}/{tamano}{ruta}" if ruta else None
