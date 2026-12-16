"""TVDB v4, solo para la numeración oficial de temporadas (modelo híbrido).

TMDB sigue siendo el catálogo (fichas, búsqueda, novedades, ids). TVDB se
consulta por el `tvdb_id` que TMDB da en external_ids, únicamente para
saber cómo reparte los episodios en temporadas oficiales, que es como los
publican los trackers (caso «Los diarios de la boticaria»: TMDB 1 temporada
de 60, oficial 3 temporadas).

API: https://api4.thetvdb.com/v4 · login con apikey (y pin si la clave es
de suscriptor) → token Bearer válido un mes.
Secretos: [tvdb] apikey = "...", pin = "..." (opcional).
"""

from __future__ import annotations

import asyncio

import httpx

from .modelos import Episodio
from .tmdb import CacheTTL, ErrorTMDB, Limitador, NoEncontrado, _fecha_iso

URL_TVDB = "https://api4.thetvdb.com/v4"


class ClienteTVDB:
    def __init__(self, apikey: str, pin: str | None = None, cliente: httpx.AsyncClient | None = None,
                 por_segundo: float = 5.0):
        self._apikey, self._pin = apikey, pin
        self._propio = cliente is None
        self._http = cliente or httpx.AsyncClient(base_url=URL_TVDB, timeout=20.0)
        self._token: str | None = None
        self._lock = asyncio.Lock()
        self._limitador = Limitador(por_segundo)
        self.cache = CacheTTL(500)

    async def cerrar(self) -> None:
        if self._propio:
            await self._http.aclose()

    async def _login(self) -> str:
        async with self._lock:
            if self._token:
                return self._token
            cuerpo = {"apikey": self._apikey} | ({"pin": self._pin} if self._pin else {})
            r = await self._http.post("/login", json=cuerpo)
            if r.status_code != 200:
                raise ErrorTMDB(r.status_code, f"TVDB login: {r.text[:200]}")
            self._token = r.json()["data"]["token"]
            return self._token

    async def _get(self, ruta: str, params: dict | None = None) -> dict:
        for intento in range(2):
            token = await self._login()
            await self._limitador.esperar()
            r = await self._http.get(ruta, params=params, headers={"Authorization": f"Bearer {token}"})
            if r.status_code == 401 and intento == 0:
                self._token = None  # caducado: login de nuevo
                continue
            if r.status_code == 404:
                raise NoEncontrado(404, ruta)
            if r.status_code >= 400:
                raise ErrorTMDB(r.status_code, f"TVDB: {r.text[:200]}")
            return r.json()
        raise ErrorTMDB(401, "TVDB: token rechazado")

    async def episodios_oficiales(self, tvdb_id: int) -> list[Episodio]:
        """Episodios en orden oficial (aired). temporada/numero = TVDB."""
        clave = f"oficial:{tvdb_id}"
        if (c := self.cache.get(clave)) is not None:
            return c
        res: list[Episodio] = []
        pagina = 0
        while pagina < 50:
            datos = await self._get(f"/series/{tvdb_id}/episodes/official", {"page": pagina})
            for e in (datos.get("data") or {}).get("episodes") or []:
                if e.get("seasonNumber") is None or e.get("number") is None:
                    continue
                res.append(Episodio(temporada=e["seasonNumber"], numero=e["number"],
                                    absoluto=e.get("absoluteNumber") or None, titulo=e.get("name"),
                                    fecha_emision=_fecha_iso(e.get("aired"))))
            if not (datos.get("links") or {}).get("next"):
                break
            pagina += 1
        self.cache.set(clave, res, 24 * 3600)
        return res
