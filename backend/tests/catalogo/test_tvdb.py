import httpx
import pytest

from sparrow.catalogo.tvdb import URL_TVDB, ClienteTVDB


@pytest.mark.asyncio
async def test_login_paginado_y_reintento_401():
    estado = {"logins": 0, "rechazar": True}

    def h(req: httpx.Request):
        if req.url.path.endswith("/login"):
            estado["logins"] += 1
            return httpx.Response(200, json={"data": {"token": f"t{estado['logins']}"}})
        if estado["rechazar"]:
            estado["rechazar"] = False
            return httpx.Response(401)
        pagina = int(req.url.params["page"])
        eps = [{"seasonNumber": 1, "number": 1, "aired": "2023-10-22"}] if pagina == 0 else \
              [{"seasonNumber": 2, "number": 1, "absoluteNumber": 25, "aired": "2025-01-10"}]
        return httpx.Response(200, json={"data": {"episodes": eps},
                                         "links": {"next": "x" if pagina == 0 else None}})

    http = httpx.AsyncClient(base_url=URL_TVDB, transport=httpx.MockTransport(h))
    c = ClienteTVDB("k", cliente=http, por_segundo=1000)
    eps = await c.episodios_oficiales(1)
    assert [(e.temporada, e.numero, e.absoluto) for e in eps] == [(1, 1, None), (2, 1, 25)]
    assert estado["logins"] == 2
    await http.aclose()
