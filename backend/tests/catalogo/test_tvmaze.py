import httpx
import pytest

from sparrow.catalogo.tvmaze import ClienteTVmaze

asyncio = pytest.mark.asyncio

SERIE = {
    "id": 1, "name": "Ejemplo",
    "_links": {"self": {"href": "https://api.tvmaze.com/shows/1"},
               "nextepisode": {"href": "https://api.tvmaze.com/episodes/99"}},
}
EPISODIO = {"season": 2, "number": 5, "name": "El regreso", "airdate": "2026-01-15"}


def _cliente(manejador) -> ClienteTVmaze:
    http = httpx.AsyncClient(base_url="https://api.tvmaze.com",
                             transport=httpx.MockTransport(manejador))
    return ClienteTVmaze(cliente=http, por_segundo=1000)


@asyncio
async def test_proximo_episodio_por_tvdb():
    def manejador(request):
        if request.url.path == "/lookup/shows":
            assert request.url.params["thetvdb"] == "81472"
            return httpx.Response(200, json=SERIE)
        if request.url.path == "/episodes/99":
            return httpx.Response(200, json=EPISODIO)
        return httpx.Response(404)

    res = await _cliente(manejador).proximo_episodio(tvdb=81472)
    assert res["temporada"] == 2 and res["numero"] == 5 and res["titulo"] == "El regreso"
    assert str(res["fecha"]) == "2026-01-15"


@asyncio
async def test_sin_siguiente_episodio_y_serie_desconocida():
    sin_next = {"id": 2, "_links": {"self": {"href": "https://api.tvmaze.com/shows/2"}}}

    def manejador(request):
        if request.url.params.get("thetvdb") == "1":
            return httpx.Response(200, json=sin_next)
        return httpx.Response(404)

    c = _cliente(manejador)
    assert await c.proximo_episodio(tvdb=1) is None       # sin nextepisode
    assert await c.proximo_episodio(tvdb=999) is None     # TVmaze no la conoce
    assert await c.proximo_episodio() is None             # sin ids no hay consulta
