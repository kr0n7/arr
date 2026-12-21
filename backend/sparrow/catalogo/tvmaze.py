"""TVmaze: datos de emisión de series (sin clave ni registro).

TMDB da la ficha, pero su dato de «próximo episodio» es pobre. TVmaze
mantiene la parrilla de emisión: con el tvdb_id (o el imdb_id) que TMDB
ya trae en external_ids se localiza la serie y su enlace `nextepisode`.

API: https://api.tvmaze.com · límite orientativo de 20 llamadas/10 s
por IP; aquí se limita a 5/s y todo va cacheado (la ficha se pide mucho
más que lo que cambia la parrilla). Cualquier fallo devuelve None: la
emisión es un extra de la ficha, nunca un bloqueo.
"""

from __future__ import annotations

import httpx

from .tmdb import CacheTTL, Limitador, _fecha_iso

URL_TVMAZE = "https://api.tvmaze.com"
TTL_EMISION = 6 * 3600


class ClienteTVmaze:
    def __init__(self, cliente: httpx.AsyncClient | None = None, por_segundo: float = 5.0,
                 cache: CacheTTL | None = None):
        self._propio = cliente is None
        self._http = cliente or httpx.AsyncClient(base_url=URL_TVMAZE, timeout=15.0)
        self._limitador = Limitador(por_segundo)
        self.cache = cache or CacheTTL(500)

    async def cerrar(self) -> None:
        if self._propio:
            await self._http.aclose()

    async def __aenter__(self) -> ClienteTVmaze:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.cerrar()

    async def _get(self, ruta: str, params: dict | None = None) -> dict | None:
        await self._limitador.esperar()
        try:
            r = await self._http.get(ruta, params=params)
        except httpx.TransportError:
            return None
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            return None
        return r.json()

    async def proximo_episodio(self, *, tvdb: int | None = None, imdb: str | None = None) -> dict | None:
        """Próximo episodio por emitir: {fecha, temporada, numero, titulo}.

        None si TVmaze no conoce la serie, si no hay episodio anunciado o
        si algo falla por el camino."""
        if not tvdb and not imdb:
            return None
        clave = f"prox:{tvdb or imdb}"
        if (c := self.cache.get(clave)) is not None:
            return c or None
        params = {"thetvdb": tvdb} if tvdb else {"imdb": imdb}
        serie = await self._get("/lookup/shows", params)
        res: dict | None = None
        href = ((serie or {}).get("_links") or {}).get("nextepisode", {}).get("href")
        if href:
            ep = await self._get(href)
            if ep:
                res = {"fecha": _fecha_iso(ep.get("airdate")), "temporada": ep.get("season"),
                       "numero": ep.get("number"), "titulo": ep.get("name") or None}
        self.cache.set(clave, res or {}, TTL_EMISION)
        return res
