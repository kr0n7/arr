"""Router /catalogo y trabajo catalogo.actualizar_obra contra Postgres real
(fixtures del núcleo en tests/conftest.py) y TMDB simulado."""

import httpx
import pytest
from sqlalchemy import select

from ecoarr import db
from ecoarr.catalogo import api as api_catalogo
from ecoarr.catalogo import dependencias
from ecoarr.catalogo.tmdb import URL_BASE, ClienteTMDB
from ecoarr.catalogo.trabajos import actualizar_obra
from ecoarr.jobs.cola import Contexto
from ecoarr.models import biblioteca as b
from ecoarr.models import catalogo as m

from .conftest import FalsoTMDB

pytestmark = pytest.mark.asyncio


@pytest.fixture
def tmdb_falso(monkeypatch):
    falso = FalsoTMDB()
    cliente = ClienteTMDB("tok", cliente=httpx.AsyncClient(base_url=URL_BASE, transport=httpx.MockTransport(falso)),
                          por_segundo=1000)
    monkeypatch.setattr(dependencias, "cliente_tmdb", lambda: cliente)
    monkeypatch.setattr(api_catalogo, "cliente_tmdb", lambda: cliente)
    monkeypatch.setattr(dependencias, "cliente_tvdb", lambda: None)
    return falso


async def _obra(admin, tmdb_id, tipo):
    r = await admin.post("/api/v1/obras", json={"tmdb_id": tmdb_id, "tipo": tipo})
    assert r.status_code == 201, r.text
    oid = r.json()["id"]
    ctx = Contexto(trabajo_id=0, tipo="catalogo.actualizar_obra", intento=1, _fabrica=db.fabrica())
    return oid, await actualizar_obra(ctx, {"obra_id": oid})


async def test_actualizar_pelicula_y_buscar_por_alias(admin, tmdb_falso):
    oid, res = await _obra(admin, 120, "pelicula")
    assert res["ok"] and res["alias"] >= 3
    r = await admin.get(f"/api/v1/obras/{oid}")
    assert r.json()["titulo"].startswith("El señor de los anillos")
    # pg_trgm sobre alias: «ESDLA» solo existe como alias, TMDB no lo encuentra.
    r = await admin.get("/api/v1/catalogo/buscar", params={"q": "esdla la comunidad"})
    item = r.json()["items"][0]
    assert item["tmdb_id"] == 120 and item["obra_id"] == oid and item["estado"] == "pedido"
    # GET /obras?q= del núcleo usa la misma normalización.
    r = await admin.get("/api/v1/obras", params={"q": "senor de los anillos"})
    assert r.json()["total"] == 1


async def test_estado_disponible_con_fichero(admin, tmdb_falso):
    oid, _ = await _obra(admin, 120, "pelicula")
    async with db.fabrica()() as s:
        s.add(b.Fichero(obra_id=oid, ruta="/peliculas/esdla.mkv"))
        await s.commit()
    r = await admin.get("/api/v1/catalogo/pelicula/120")
    f = r.json()
    assert f["estado"] == "disponible" and f["resumen"] and f["fecha_estreno"] == "2001-12-18"


async def test_boticaria_mapa_desde_grupo_tmdb(admin, tmdb_falso):
    oid, res = await _obra(admin, 220542, "serie")
    assert res["mapa"] == "grupo:seasons" and res["episodios"] == 7
    r = await admin.get(f"/api/v1/catalogo/obras/{oid}/mapa-temporadas")
    assert r.json()["texto"] == "1: 1-2\n2: 3-4\n3: 5-6"
    async with db.fabrica()() as s:
        abs_ = (await s.execute(select(m.Episodio.numero, m.Episodio.numero_absoluto)
                                .join(m.Temporada).where(m.Temporada.numero == 1)
                                .order_by(m.Episodio.numero))).all()
    assert [a for _, a in abs_] == [1, 2, 3, 4, 5, 6]
    f = (await admin.get("/api/v1/catalogo/serie/220542")).json()
    assert f["anime"] and f["en_emision"] and f["estado"] == "pedido"


async def test_mapa_manual_gana_y_valida(admin, usuario, tmdb_falso):
    oid, _ = await _obra(admin, 220542, "serie")
    url = f"/api/v1/catalogo/obras/{oid}/mapa-temporadas"
    assert (await admin.put(url, json={"texto": "1: 1-3\n2: 2-6"})).status_code == 422
    assert (await usuario.put(url, json={"texto": "1: 1-6"})).status_code == 403
    assert (await admin.put(url, json={"texto": "1: 1-3\n2: 4-"})).status_code == 200
    ctx = Contexto(trabajo_id=0, tipo="catalogo.actualizar_obra", intento=1, _fabrica=db.fabrica())
    assert (await actualizar_obra(ctx, {"obra_id": oid}))["mapa"] == "manual"
    assert (await admin.get(url)).json()["texto"] == "1: 1-3\n2: 4-"


async def test_novedades_y_parsear(admin, tmdb_falso):
    r = await admin.get("/api/v1/catalogo/novedades")
    secciones = {s["id"]: s for s in r.json()}
    assert secciones["tendencias"]["items"][0]["tmdb_id"] == 120
    assert secciones["cines"]["titulo"] == "En cines en España"
    r = await admin.get("/api/v1/catalogo/parsear", params={"nombre": "Serie S01E02 1080p Castellano"})
    assert r.json()["episodios"] == [2]


async def test_requiere_sesion(cliente, tmdb_falso):
    assert (await cliente.get("/api/v1/catalogo/buscar", params={"q": "x"})).status_code == 401


async def test_404_tmdb(admin, tmdb_falso):
    r = await admin.get("/api/v1/catalogo/pelicula/999")
    assert r.status_code == 404 and r.json()["codigo"] == "no_encontrado"


async def test_sin_token_tmdb_503_y_tmdb_caido_502(admin, monkeypatch):
    dependencias.cliente_tmdb.cache_clear()
    r = await admin.get("/api/v1/catalogo/novedades")
    assert r.status_code == 503 and r.json()["codigo"] == "secreto_faltante"

    def caido(_req):
        raise httpx.ConnectError("sin red")

    cliente = ClienteTMDB("tok", cliente=httpx.AsyncClient(base_url=URL_BASE, transport=httpx.MockTransport(caido)),
                          por_segundo=1000, reintentos=0)
    monkeypatch.setattr(api_catalogo, "cliente_tmdb", lambda: cliente)
    r = await admin.get("/api/v1/catalogo/buscar", params={"q": "algo"})
    assert r.status_code == 502 and r.json()["codigo"] == "servicio_externo"


async def test_peticion_rellena_la_ficha_sin_worker(admin, tmdb_falso):
    r = await admin.post("/api/v1/peticiones", json={"tmdb_id": 120, "tipo": "pelicula"})
    assert r.status_code == 201, r.text
    obra = r.json()["obra"]
    assert obra["titulo"].startswith("El señor de los anillos") and obra["anio"] == 2001
    r = await admin.post("/api/v1/peticiones", json={"tmdb_id": 999999, "tipo": "pelicula"})
    assert r.status_code == 404
