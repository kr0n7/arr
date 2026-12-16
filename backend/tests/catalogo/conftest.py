"""TMDB falso: respuestas con la forma real de la API v3 (campos mínimos)."""


import httpx
import pytest
import pytest_asyncio

from sparrow.catalogo.servicio import AliasEnMemoria, Catalogo
from sparrow.catalogo.tmdb import URL_BASE, ClienteTMDB

PELI_SENOR = {
    "id": 120, "title": "El señor de los anillos: La comunidad del anillo",
    "original_title": "The Lord of the Rings: The Fellowship of the Ring", "original_language": "en",
    "release_date": "2001-12-18", "overview": "En la Tierra Media...", "popularity": 80.0, "vote_average": 8.4,
    "poster_path": "/p.jpg", "backdrop_path": "/b.jpg", "genres": [{"id": 12, "name": "Aventura"}],
    "runtime": 179, "status": "Released", "imdb_id": "tt0120737",
    "external_ids": {"imdb_id": "tt0120737"},
    "alternative_titles": {"titles": [
        {"iso_3166_1": "MX", "title": "El señor de los anillos: La comunidad del anillo", "type": ""},
        {"iso_3166_1": "ES", "title": "ESDLA: La comunidad", "type": ""},
        {"iso_3166_1": "JP", "title": "ロード・オブ・ザ・リング", "type": ""},
    ]},
    "translations": {"translations": [
        {"iso_3166_1": "ES", "iso_639_1": "es", "data": {"title": "", "overview": "En la Tierra Media..."}},
        {"iso_3166_1": "ES", "iso_639_1": "ca", "data": {"title": "El Senyor dels Anells: La germandat de l'anell"}},
    ]},
}

SERIE_INSPECTOR = {
    "id": 1000, "name": "El inspector Gadget", "original_name": "Inspector Gadget", "original_language": "en",
    "first_air_date": "1983-09-12", "overview": "", "popularity": 12.0, "episode_run_time": [22],
    "status": "Ended", "genres": [{"id": 16, "name": "Animación"}],
    "external_ids": {"imdb_id": "tt0086732", "tvdb_id": 72497},
    "alternative_titles": {"results": [{"iso_3166_1": "ES", "title": "Inspector Gadget (1983)", "type": ""}]},
    "translations": {"translations": [
        {"iso_3166_1": "US", "iso_639_1": "en", "data": {"name": "Inspector Gadget", "overview": "Bumbling detective."}},
    ]},
    "seasons": [
        {"season_number": 0, "name": "Especiales", "episode_count": 2, "air_date": None},
        {"season_number": 1, "name": "Temporada 1", "episode_count": 65, "air_date": "1983-09-12"},
    ],
    "episode_groups": {"results": [{"id": "grp1", "name": "Orden absoluto", "type": 2, "episode_count": 86}]},
}

TEMPORADA_1 = {
    "season_number": 1, "name": "Temporada 1", "air_date": "1983-09-12", "overview": "",
    "episodes": [
        {"season_number": 1, "episode_number": 1, "name": "Gadget y el ladrón", "air_date": "1983-09-12", "runtime": 22},
        {"season_number": 1, "episode_number": 2, "name": "Episodio 2", "air_date": None},
    ],
}


# «Los diarios de la boticaria» en pequeño: TMDB 1 temporada (6 eps aquí,
# 60 en la realidad) y grupo «Seasons» con 3 temporadas oficiales.
BOTICARIA = {
    "id": 220542, "name": "Los diarios de la boticaria", "original_name": "薬屋のひとりごと",
    "original_language": "ja", "first_air_date": "2023-10-22", "overview": "Maomao...", "popularity": 50.0,
    "status": "Returning Series", "genres": [{"id": 16, "name": "Animación"}],
    "external_ids": {"tvdb_id": 425939},
    "alternative_titles": {"results": [{"iso_3166_1": "US", "title": "The Apothecary Diaries", "type": ""}]},
    "translations": {"translations": []},
    "seasons": [{"season_number": 0, "name": "Especiales", "episode_count": 1},
                {"season_number": 1, "name": "Temporada 1", "episode_count": 6, "air_date": "2023-10-22"}],
    "episode_groups": {"results": [
        {"id": "seasons", "name": "Seasons", "type": 6, "episode_count": 7},
        {"id": "cours", "name": "Cours", "type": 7, "episode_count": 6}]},
}
BOTICARIA_T0 = {"season_number": 0, "name": "Especiales", "episodes": [
    {"season_number": 0, "episode_number": 1, "name": "Corto", "air_date": "2023-11-01"}]}
BOTICARIA_T1 = {"season_number": 1, "name": "Temporada 1", "episodes": [
    {"season_number": 1, "episode_number": n, "name": f"Ep {n}", "air_date": f"2024-01-{n:02d}"} for n in range(1, 7)]}
BOTICARIA_GRUPO = {"groups": [
    {"order": 0, "name": "Specials", "episodes": [{"order": 0, "season_number": 0, "episode_number": 1}]},
    *[{"order": t, "name": f"Season {t}", "episodes": [
        {"order": i, "name": f"Ep {n}", "season_number": 1, "episode_number": n}
        for i, n in enumerate(range(2 * t - 1, 2 * t + 1))]} for t in (1, 2, 3)],
]}


def _busqueda_peliculas(query: str, year: str | None):
    q = query.lower()
    if year and year not in ("2001", "2002"):
        return []
    if "senor de los anillos" in q or "señor de los anillos" in q or "lord of the rings" in q:
        item = {k: PELI_SENOR[k] for k in ("id", "title", "original_title", "release_date", "overview",
                                           "popularity", "vote_average", "poster_path", "backdrop_path")}
        return [item]
    return []


def _busqueda_series(query: str, year: str | None):
    q = query.lower()
    if "inspector gadget" in q:
        return [{k: SERIE_INSPECTOR[k] for k in ("id", "name", "original_name", "first_air_date", "overview", "popularity")}]
    return []


class FalsoTMDB:
    def __init__(self):
        self.llamadas: list[httpx.Request] = []
        self.fallos_429 = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.llamadas.append(request)
        assert request.headers["Authorization"] == "Bearer tok"
        if self.fallos_429:
            self.fallos_429 -= 1
            return httpx.Response(429, headers={"Retry-After": "0"})
        ruta = request.url.path.removeprefix("/3")
        p = request.url.params
        if ruta == "/search/movie":
            return httpx.Response(200, json={"results": _busqueda_peliculas(p["query"], p.get("year"))})
        if ruta == "/search/tv":
            return httpx.Response(200, json={"results": _busqueda_series(p["query"], p.get("first_air_date_year"))})
        if ruta == "/movie/120":
            return httpx.Response(200, json=PELI_SENOR)
        if ruta == "/tv/1000":
            return httpx.Response(200, json=SERIE_INSPECTOR)
        if ruta == "/tv/1000/season/1":
            return httpx.Response(200, json=TEMPORADA_1)
        if ruta == "/tv/220542":
            return httpx.Response(200, json=BOTICARIA)
        if ruta == "/tv/220542/season/0":
            return httpx.Response(200, json=BOTICARIA_T0)
        if ruta == "/tv/220542/season/1":
            return httpx.Response(200, json=BOTICARIA_T1)
        if ruta == "/tv/episode_group/seasons":
            return httpx.Response(200, json=BOTICARIA_GRUPO)
        if ruta.startswith("/trending/"):
            return httpx.Response(200, json={"results": [
                {**_busqueda_peliculas("lord of the rings", None)[0], "media_type": "movie"},
                {**_busqueda_series("inspector gadget", None)[0], "media_type": "tv"},
                {"id": 5, "name": "Persona", "media_type": "person"},
            ]})
        if ruta in ("/movie/upcoming", "/movie/popular", "/tv/on_the_air", "/tv/popular"):
            return httpx.Response(200, json={"results": [], "total_pages": 1, "total_results": 0})
        if ruta == "/movie/now_playing":
            assert p["region"] == "ES"
            return httpx.Response(200, json={"results": _busqueda_peliculas("lord of the rings", None)})
        if ruta == "/find/72497":
            assert p["external_source"] == "tvdb_id"
            return httpx.Response(200, json={"movie_results": [], "tv_results": _busqueda_series("inspector gadget", None)})
        if ruta == "/tv/episode_group/grp1":
            return httpx.Response(200, json={"groups": [
                {"order": 0, "name": "Specials", "episodes": [
                    {"order": 0, "name": "Corto", "season_number": 0, "episode_number": 1}]},
                {"order": 1, "name": "Season 1", "episodes": [
                    {"order": 0, "name": "A", "season_number": 1, "episode_number": 1},
                    {"order": 1, "name": "B", "season_number": 1, "episode_number": 2}]},
                {"order": 2, "name": "Season 2", "episodes": [
                    {"order": 0, "name": "C", "season_number": 1, "episode_number": 3}]},
            ]})
        return httpx.Response(404, json={"status_message": "not found"})


@pytest.fixture
def falso():
    return FalsoTMDB()


@pytest_asyncio.fixture
async def catalogo(falso):
    http = httpx.AsyncClient(base_url=URL_BASE, transport=httpx.MockTransport(falso))
    tmdb = ClienteTMDB("tok", cliente=http, por_segundo=1000)
    yield Catalogo(tmdb, AliasEnMemoria())
    await http.aclose()
