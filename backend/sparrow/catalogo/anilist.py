"""AniList: fuente de verdad para el anime (GraphQL, sin clave).

TMDB no tiene género «anime»: Sparrow lo deduce (animación + japonés) y
esa regla falla con obras mal fichadas o migradas sin géneros. AniList
solo cataloga anime, así que una coincidencia clara ahí manda sobre la
regla: si AniList conoce la obra como anime, es anime. Sin coincidencia
clara no se decide nada y vale la regla de TMDB.

API: https://graphql.anilist.co (POST GraphQL), sin clave ni registro.
Límite declarado: 90 peticiones/min; aquí se limita a 1/s y ante un 429
se respeta Retry-After antes de reintentar.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable

import httpx

from sparrow.errores import ErrorServicioExterno

from .modelos import TipoObra
from .normalizar import normalizar
from .tmdb import TTL_FICHA, TTL_LISTADO, CacheTTL, Limitador

URL_ANILIST = "https://graphql.anilist.co"

# Formatos de AniList que cuentan como obra de cada tipo. MUSIC, CM y PV
# (videoclips y anuncios) nunca son coincidencia: no son obras.
FORMATOS = {
    TipoObra.PELICULA: {"MOVIE"},
    TipoObra.SERIE: {"TV", "TV_SHORT", "OVA", "ONA", "SPECIAL", "TV_SPECIAL"},
}

_CAMPOS = """
id format countryOfOrigin startDate { year } season seasonYear
title { romaji english native } synonyms
"""

_CONSULTA_BUSCAR = (
    "query ($search: String, $type: MediaType) {\n"
    "  Page(perPage: 5) { media(search: $search, type: $type, sort: SEARCH_MATCH) {"
    + _CAMPOS + "} }\n}"
)

_CONSULTA_ID = "query ($id: Int) { Media(id: $id, type: ANIME) {" + _CAMPOS + "} }"

_CONSULTA_RECOMENDACIONES = (
    "query ($id: Int) { Media(id: $id, type: ANIME) {"
    " recommendations(perPage: 25, sort: RATING_DESC) { nodes { rating"
    " mediaRecommendation { id format meanScore genres startDate { year }"
    " title { romaji english native } synonyms } } } } }"
)


class ErrorAniList(ErrorServicioExterno):
    pass


def titulos_de(media: dict) -> list[str]:
    """Todos los títulos con los que AniList conoce la obra."""
    t = media.get("title") or {}
    res = [t.get("romaji"), t.get("english"), t.get("native")]
    res += media.get("synonyms") or []
    return [x for x in res if x]


def _clave(titulo: str) -> str:
    """Clave comparable; las de menos de 3 letras no identifican nada
    (un título solo en japonés se reduce a casi nada al normalizar)."""
    n = normalizar(titulo)
    return n if len(n) >= 3 else ""


def coincidencia_clara(media: dict, titulos: Iterable[str], tipo: TipoObra, anio: int | None) -> bool:
    """¿Es `media` sin duda la obra buscada? Formato compatible con el
    tipo, un título idéntico tras normalizar y, si se conocen los dos
    años, diferencia de ±1 como mucho (los remakes comparten nombre:
    «Kenshin» 1996 frente a 2023)."""
    if media.get("format") not in FORMATOS[tipo]:
        return False
    anio_al = (media.get("startDate") or {}).get("year")
    if anio and anio_al and abs(anio - anio_al) > 1:
        return False
    buscados = {c for t in titulos if (c := _clave(t))}
    return any(_clave(t) in buscados for t in titulos_de(media))


class ClienteAniList:
    def __init__(self, cliente: httpx.AsyncClient | None = None, por_segundo: float = 1.0,
                 cache: CacheTTL | None = None):
        self._propio = cliente is None
        self._http = cliente or httpx.AsyncClient(timeout=20.0)
        self._limitador = Limitador(por_segundo)
        self.cache = cache or CacheTTL(500)

    async def cerrar(self) -> None:
        if self._propio:
            await self._http.aclose()

    async def __aenter__(self) -> ClienteAniList:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.cerrar()

    async def _post(self, consulta: str, variables: dict) -> dict:
        espera = 2.0
        for intento in range(4):
            await self._limitador.esperar()
            try:
                r = await self._http.post(URL_ANILIST, json={"query": consulta, "variables": variables},
                                          headers={"Accept": "application/json"})
            except httpx.TransportError as e:
                if intento == 3:
                    raise ErrorAniList(f"AniList sin conexión: {e.__class__.__name__}") from e
                await asyncio.sleep(espera)
                espera *= 2
                continue
            if r.status_code == 429 and intento < 3:
                retry = r.headers.get("Retry-After")
                await asyncio.sleep(float(retry) if retry and retry.isdigit() else espera)
                espera *= 2
                continue
            if r.status_code >= 400:
                raise ErrorAniList(f"AniList {r.status_code}: {r.text[:200]}")
            datos = r.json()
            if datos.get("errors"):
                raise ErrorAniList(f"AniList: {datos['errors'][0].get('message', 'error GraphQL')}")
            return datos.get("data") or {}
        raise ErrorAniList("AniList: demasiados 429 seguidos")

    async def por_id(self, anilist_id: int) -> dict | None:
        clave = f"id:{anilist_id}"
        if (c := self.cache.get(clave)) is not None:
            return c or None
        datos = await self._post(_CONSULTA_ID, {"id": anilist_id})
        media = datos.get("Media")
        self.cache.set(clave, media or {}, TTL_FICHA)
        return media

    async def buscar(self, titulo: str) -> list[dict]:
        clave = f"buscar:{titulo}"
        if (c := self.cache.get(clave)) is not None:
            return c
        datos = await self._post(_CONSULTA_BUSCAR, {"search": titulo, "type": "ANIME"})
        res = ((datos.get("Page") or {}).get("media")) or []
        self.cache.set(clave, res, TTL_LISTADO)
        return res

    async def recomendaciones(self, anilist_id: int) -> list[dict]:
        """«Si te gustó esta, prueba…» según los usuarios de AniList.
        Devuelve los media recomendados (con rating de la recomendación)."""
        clave = f"recs:{anilist_id}"
        if (c := self.cache.get(clave)) is not None:
            return c
        datos = await self._post(_CONSULTA_RECOMENDACIONES, {"id": anilist_id})
        nodos = ((datos.get("Media") or {}).get("recommendations") or {}).get("nodes") or []
        res = []
        for n in nodos:
            media = n.get("mediaRecommendation")
            if media:
                res.append({**media, "_rating": n.get("rating") or 0})
        self.cache.set(clave, res, TTL_FICHA)
        return res


async def resolver(cliente: ClienteAniList, *, titulos: list[str], tipo: TipoObra,
                   anio: int | None, anilist_id: int | None = None) -> dict | None:
    """La ficha de AniList de la obra si hay coincidencia clara; None si
    no la hay (ahí manda la regla de TMDB, no se fuerza nada)."""
    if anilist_id:
        media = await cliente.por_id(anilist_id)
        if media is not None and media.get("format") in FORMATOS[tipo]:
            return media
    vistos: set[str] = set()
    for titulo in titulos:
        clave = _clave(titulo)
        if not clave or clave in vistos:
            continue
        vistos.add(clave)
        for media in await cliente.buscar(titulo):
            if coincidencia_clara(media, titulos, tipo, anio):
                return media
    return None
