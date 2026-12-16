import json
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest

from sparrow.indexadores.hdolimpo import HDOlimpo, keywords
from sparrow.indexadores.http import ClienteIndexador
from sparrow.indexadores.huella import construir_huella
from sparrow.indexadores.modelos import ConfigIndexador, Consulta, Origen
from sparrow.indexadores.base import ErrorLogin
from sparrow.indexadores.sesiones import SesionesEnMemoria
from tests.indexadores.falsos import Grabadora, ReservarFalso, sin_espera

UA = "Prowlarr/2.0.0.0 (alpine 3.22.0)"
FIX = Path(__file__).parent / "fixtures"


def montar(responder, **kw):
    cfg = ConfigIndexador(id=1, nombre="HD-Olimpo", tipo="hdolimpo",
                          url_base="https://hd-olimpo.club/", secretos={"token": "SECRETO"})
    g = Grabadora(responder)
    res = ReservarFalso(**kw)
    cli = ClienteIndexador(cfg, construir_huella(cfg, UA), res, SesionesEnMemoria(),
                           transporte=g.transporte(), dormir=sin_espera)
    return HDOlimpo(cfg, cli), g, res


def ok_json(req):
    return httpx.Response(200, json=json.loads((FIX / "hdolimpo.json").read_text()))


def test_keywords_como_prowlarr():
    assert keywords(Consulta(texto="Mr.Robot", temporada=1, episodio=2)) == "Mr Robot S01E02"
    assert keywords(Consulta(temporada=3)) == "S03"
    assert keywords(Consulta()) == ""


async def test_peticion_identica_a_definicion():
    a, g, res = montar(ok_json)
    out = await a.buscar(Consulta(tmdb_id=1234, temporada=1, episodio=2, categorias=["2"]))
    req = g.peticiones[0]
    partes = urlsplit(str(req.url))
    assert partes.path == "/api/torrents/filter"
    assert parse_qsl(partes.query) == [
        ("categories[]", "2"), ("name", "S01E02"), ("seasonNumber", "1"),
        ("episodeNumber", "2"), ("tmdbId", "1234"), ("sortField", "created_at"),
        ("sortDirection", "desc"), ("perPage", "100"),
    ]
    assert req.headers["authorization"] == "Bearer SECRETO"
    assert req.headers["user-agent"] == UA
    assert req.headers["accept-encoding"] == "gzip, br"
    assert "accept" not in req.headers and "referer" not in req.headers and "cookie" not in req.headers
    assert [(l.tipo, l.origen, l.codigo_http) for l in res.llamadas] == [("consulta", "busqueda", 200)]
    assert len(out) == 2


async def test_parseo_resultados():
    a, _, _ = montar(ok_json)
    r1, r2 = await a.buscar(Consulta(texto="x"))
    assert r1.titulo == "El Inspector T01 1080p WEB-DL Castellano"
    assert r1.factor_descarga == 0.5 and r1.imdb_id == "tt0098765" and r1.tvdb_id is None
    assert r1.fecha.year == 2026 and r1.seed_minimo_segundos == 345600
    # un solo fichero: título = nombre del fichero; featured = freeleech + doble subida
    assert r2.titulo.startswith("Pelicula.2020.1080p")
    assert (r2.factor_descarga, r2.factor_subida) == (0.0, 2.0)


async def test_rss_se_registra_como_rss():
    a, _, res = montar(ok_json)
    await a.rss()
    assert res.llamadas[0].tipo == "rss"


async def test_token_rechazado():
    a, _, res = montar(lambda r: httpx.Response(401))
    with pytest.raises(ErrorLogin):
        await a.buscar(Consulta(texto="x"))
    assert res.llamadas[0].codigo_http == 401


async def test_grab_y_presupuesto():
    def resp(req):
        if "download" in req.url.path:
            return httpx.Response(200, content=b"d8:announce...e")
        return ok_json(req)

    a, g, res = montar(resp, max_grabs=1)
    r1, r2 = await a.buscar(Consulta(texto="x"))
    d = await a.descargar(r1, Origen.PETICION)
    assert d.torrent.startswith(b"d")
    assert g.peticiones[-1].headers["authorization"] == "Bearer SECRETO"
    with pytest.raises(Exception):
        await a.descargar(r2, Origen.PETICION)
    assert len(g.peticiones) == 2  # el segundo grab no sale a la red


async def test_sin_ua_de_prowlarr_no_hay_peticion():
    from sparrow.indexadores.huella import HuellaIncompleta

    cfg = ConfigIndexador(id=1, nombre="x", tipo="hdolimpo", url_base="https://x/")
    with pytest.raises(HuellaIncompleta):
        construir_huella(cfg, None)
