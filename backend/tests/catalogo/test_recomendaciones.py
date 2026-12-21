"""Recomendaciones: perfil de gustos (lógica pura), generación con TMDB
simulado y lectura desde la API (lo ya en biblioteca sale de la lista)."""

from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy import select

from sparrow.catalogo.modelos import ResultadoBusqueda, TipoObra
from sparrow.catalogo.recomendaciones import (
    Candidato, DatosObra, ObraEnBiblioteca, _cruce_titulo, accion_cruce,
    construir_perfil, fusionar, generar_recomendaciones, ordenar,
    perfil_a_json, puntuar, sin_repetir, vale,
)
from sparrow.catalogo.servicio import AliasEnMemoria, Catalogo
from sparrow.catalogo.tmdb import URL_BASE, ClienteTMDB
from sparrow.models import Ajuste, Trabajo
from sparrow.models import biblioteca as b
from sparrow.models import catalogo as m

pytestmark = pytest.mark.asyncio


def obra(tipo, tmdb_id, titulo, **kw) -> DatosObra:
    return DatosObra(tipo=tipo, tmdb_id=tmdb_id, titulo=titulo, **kw)


def test_perfil_generos_y_semillas():
    obras = [
        obra(TipoObra.SERIE, 1, "Dibujos largos", generos=[16, 35], episodios_en_disco=200, anime=False),
        obra(TipoObra.SERIE, 2, "Dibujos cortos", generos=[16], episodios_en_disco=3, anime=False),
        obra(TipoObra.SERIE, 3, "Anime de robots", generos=[16, 10759], episodios_en_disco=90, anime=True),
        obra(TipoObra.PELICULA, 4, "Peli de aventuras", generos=[12], tiene_ficheros=True, nota=8.0),
        obra(TipoObra.PELICULA, 5, "Otra peli", generos=[12, 35], tiene_ficheros=True, nota=6.0),
    ]
    p = construir_perfil(obras)
    assert (p.total, p.series, p.peliculas, p.anime_series) == (5, 3, 2, 1)
    assert p.generos_serie[16] == 1.0 and p.generos_serie[35] < 1.0
    assert p.generos_pelicula[12] == 1.0
    assert p.nota_media == 7.0
    # Semilla de series: la de más episodios en disco; el anime va aparte.
    assert p.semillas_series[0].titulo == "Dibujos largos"
    assert [o.titulo for o in p.semillas_anime] == ["Anime de robots"]
    assert all(not o.anime for o in p.semillas_peliculas)


def test_perfil_lo_visto_pesa_mas():
    obras = [
        obra(TipoObra.SERIE, 1, "Serie A", generos=[18], episodios_en_disco=50),
        obra(TipoObra.SERIE, 2, "Serie B", generos=[18], episodios_en_disco=50),
    ]
    p = construir_perfil(obras, vistas={"serie b"})
    assert p.semillas_series[0].titulo == "Serie B"
    resumen = perfil_a_json(p)
    assert resumen["series"] == 2 and resumen["generos_series"]


def test_puntuar_y_vale():
    p = construir_perfil([obra(TipoObra.SERIE, 1, "X", generos=[16, 35], episodios_en_disco=10)])
    afin = puntuar([16, 35], TipoObra.SERIE, 8.0, 50.0, p)
    lejos = puntuar([27], TipoObra.SERIE, 8.0, 50.0, p)
    assert afin > lejos
    buena = Candidato(item=ResultadoBusqueda(tmdb_id=9, tipo=TipoObra.SERIE, titulo="Y",
                                             titulo_original="Y", nota=7.5), votos=100)
    mala = Candidato(item=ResultadoBusqueda(tmdb_id=10, tipo=TipoObra.SERIE, titulo="Z",
                                            titulo_original="Z", nota=5.0), votos=100)
    assert vale(buena) and not vale(mala)


def test_fusionar_y_sin_repetir():
    def cand(tid):
        return Candidato(item=ResultadoBusqueda(tmdb_id=tid, tipo=TipoObra.SERIE,
                                                titulo=f"T{tid}", titulo_original=f"T{tid}"), votos=50)
    res: dict = {}
    fusionar(res, [cand(1), cand(2)])
    fusionar(res, [cand(1)])
    assert res[(TipoObra.SERIE, 1)].semillas == 2
    secciones = sin_repetir([("a", "A", [cand(1), cand(2)]), ("b", "B", [cand(2), cand(3)])])
    assert [c.item.tmdb_id for c in secciones[1][2]] == [3]


# --- Cruce por título (lógica pura) -------------------------------------------

def _res(tmdb_id, titulo, anio, tipo=TipoObra.SERIE, original=None):
    return ResultadoBusqueda(tmdb_id=tmdb_id, tipo=tipo, titulo=titulo,
                             titulo_original=original or titulo, anio=anio, nota=8.0)


def _bib(obra_id, tmdb_id, titulo, anio, estado, tipo=TipoObra.SERIE, **kw):
    return ObraEnBiblioteca(obra_id=obra_id, tipo=tipo, tmdb_id=tmdb_id, titulo=titulo,
                            anio=anio, estado=estado, **kw)


def test_accion_cruce():
    item = _res(2000, "Serie afín", 1990)
    # Su serie a medias: se queda como parcial completable, aunque sea otra edición.
    assert accion_cruce(item, _bib(1, 3000, "Serie afín", 1985, "parcial", faltan_emitidos=5)) == "parcial"
    # «Parcial» sin episodios que completar (ficheros sin casar): resuelta.
    assert accion_cruce(item, _bib(1, 3000, "Serie afín", 1990, "parcial")) == "excluir"
    # Otra edición de algo completo: se queda con distintivo.
    assert accion_cruce(item, _bib(1, 3000, "Serie afín", 1985, "disponible")) == "distintivo"
    # Misma edición ya resuelta (completa, pedida o vigilada): fuera.
    assert accion_cruce(item, _bib(1, 3000, "Serie afín", 1990, "disponible")) == "excluir"
    assert accion_cruce(item, _bib(1, 3000, "Serie afín", 1990, "pedido")) == "excluir"
    assert accion_cruce(item, _bib(1, 3000, "Serie afín", 1990, "vigilado")) == "excluir"
    # Película completa de otro año: distintivo; del mismo año: excluir.
    peli = _res(2000, "Peli", 2019, tipo=TipoObra.PELICULA)
    assert accion_cruce(peli, _bib(1, 3000, "Peli", 1994, "disponible", tipo=TipoObra.PELICULA)) == "distintivo"
    assert accion_cruce(peli, _bib(1, 3000, "Peli", 2019, "disponible", tipo=TipoObra.PELICULA)) == "excluir"


def test_cruce_titulo_elige_y_respeta_tipo():
    parcial = _bib(1, 3000, "Doraemon", 1979, "parcial", faltan_emitidos=5, faltan_temporadas=[1])
    completa = _bib(2, 3001, "Doraemon", 1979, "disponible")
    indice = {(TipoObra.SERIE, "doraemon el gato cosmico"): [completa, parcial]}
    item = _res(65733, "Doraemon, el gato cósmico", 2005)
    # Casa por el alias normalizado y manda la parcial sobre la completa.
    assert _cruce_titulo(item, indice) is parcial
    # Otro tipo con el mismo título no casa.
    peli = _res(65733, "Doraemon, el gato cósmico", 2005, tipo=TipoObra.PELICULA)
    assert _cruce_titulo(peli, indice) is None
    # El mismo id no es un cruce por título.
    mismo = _res(3000, "Doraemon, el gato cósmico", 1979)
    assert _cruce_titulo(mismo, indice) is completa


# --- Generación con TMDB simulado ---------------------------------------------

SERIE_BASE = {
    "id": 1000, "name": "El inspector Gadget", "original_name": "Inspector Gadget",
    "original_language": "en", "first_air_date": "1983-09-12", "overview": "",
    "popularity": 12.0, "status": "Ended", "genres": [{"id": 16, "name": "Animación"}],
    "external_ids": {},
}
AFIN = {
    "id": 2000, "name": "Serie afín", "original_name": "Afin", "original_language": "en",
    "first_air_date": "1990-05-01", "overview": "Una serie que encaja.", "popularity": 40.0,
    "vote_average": 8.1, "vote_count": 600, "genre_ids": [16, 35], "poster_path": "/a.jpg",
}


def manejador(request: httpx.Request) -> httpx.Response:
    ruta = request.url.path.removeprefix("/3")
    if ruta == "/tv/1000":
        return httpx.Response(200, json=SERIE_BASE)
    if ruta == "/tv/1000/recommendations":
        return httpx.Response(200, json={"results": [AFIN], "total_pages": 1})
    if ruta.startswith("/discover/"):
        return httpx.Response(200, json={"results": [], "total_pages": 1})
    return httpx.Response(404, json={"status_message": "not found"})


@pytest.fixture
def catalogo_falso():
    http = httpx.AsyncClient(base_url=URL_BASE, transport=httpx.MockTransport(manejador))
    tmdb = ClienteTMDB("tok", cliente=http, por_segundo=1000)
    return Catalogo(tmdb, AliasEnMemoria())


async def _obra_bd(sesion, tmdb_id=1000, con_fichero=True):
    fila = m.Obra(tmdb_id=tmdb_id, tipo="serie", titulo="El inspector Gadget",
                  titulo_original="Inspector Gadget", idioma_original="en", anime=False, ids_externos={})
    sesion.add(fila)
    await sesion.flush()
    if con_fichero:
        sesion.add(b.Fichero(obra_id=fila.id, ruta=f"/series/gadget/{tmdb_id}.mkv"))
        await sesion.flush()
    return fila


async def test_generar_guarda_instantanea(sesion, catalogo_falso):
    await _obra_bd(sesion)
    res = await generar_recomendaciones(sesion, catalogo_falso)
    await sesion.commit()
    assert res["obras"] == 1
    fila = await sesion.get(Ajuste, "recomendaciones.v1")
    assert fila is not None
    valor = fila.valor
    assert valor["perfil"]["series"] == 1
    assert valor["perfil"]["generos_series"][0] == "Animación"
    secciones = {s["id"]: s for s in valor["secciones"]}
    assert "rec_porque" in secciones
    items = secciones["rec_porque"]["items"]
    assert [i["tmdb_id"] for i in items] == [2000]
    assert items[0]["motivo"] == "Porque tienes El inspector Gadget"


async def test_generar_excluye_lo_que_ya_esta(sesion, catalogo_falso):
    await _obra_bd(sesion)
    # La afín también es ya una obra: no puede salir recomendada.
    sesion.add(m.Obra(tmdb_id=2000, tipo="serie", titulo="Serie afín", ids_externos={}))
    await sesion.flush()
    res = await generar_recomendaciones(sesion, catalogo_falso)
    await sesion.commit()
    assert res["secciones"].get("rec_porque", 0) == 0


async def _items_generados(sesion):
    fila = await sesion.get(Ajuste, "recomendaciones.v1")
    return [i for s in fila.valor["secciones"] for i in s["items"]]


async def _obra_afin_bd(sesion, tmdb_id=2001, anio=1990):
    """Su edición de «Serie afín» (la candidata es la 2000): otro id, mismo título."""
    fila = m.Obra(tmdb_id=tmdb_id, tipo="serie", titulo="Serie afín", titulo_original="Afin",
                  anio=anio, idioma_original="en", anime=False, ids_externos={})
    sesion.add(fila)
    await sesion.flush()
    sesion.add(b.Fichero(obra_id=fila.id, ruta=f"/series/afin/{tmdb_id}.mkv"))
    await sesion.flush()
    return fila


async def test_generar_cruce_titulo_misma_edicion_excluye(sesion, catalogo_falso):
    await _obra_bd(sesion)
    await _obra_afin_bd(sesion, anio=1990)  # misma edición que la candidata, otro id
    await generar_recomendaciones(sesion, catalogo_falso)
    await sesion.commit()
    assert all(i["tmdb_id"] != 2000 for i in await _items_generados(sesion))


async def test_generar_cruce_titulo_otra_edicion_distintivo(sesion, catalogo_falso):
    await _obra_bd(sesion)
    await _obra_afin_bd(sesion, anio=1985)  # su edición es la de 1985; la candidata, la de 1990
    await generar_recomendaciones(sesion, catalogo_falso)
    await sesion.commit()
    items = [i for i in await _items_generados(sesion) if i["tmdb_id"] == 2000]
    assert len(items) == 1
    assert items[0]["otra_edicion_anio"] == 1985
    assert items[0]["estado"] == "no_disponible"


async def _serie_parcial_bd(sesion, tmdb_id=2001, titulo="Serie afín"):
    """Serie suya a medias: 3 episodios emitidos vigilados, 1 con fichero."""
    fila = m.Obra(tmdb_id=tmdb_id, tipo="serie", titulo=titulo, titulo_original="Afin",
                  anio=1985, idioma_original="en", anime=False, ids_externos={}, vigilada=True)
    sesion.add(fila)
    await sesion.flush()
    t = m.Temporada(obra_id=fila.id, numero=1, vigilada=True)
    sesion.add(t)
    await sesion.flush()
    pasado = date.today() - timedelta(days=7)
    eps = []
    for n in range(1, 4):
        ep = m.Episodio(obra_id=fila.id, temporada_id=t.id, numero=n,
                        fecha_emision=pasado, vigilado=True)
        sesion.add(ep)
        eps.append(ep)
    await sesion.flush()
    sesion.add(b.Fichero(obra_id=fila.id, episodio_id=eps[0].id, ruta=f"/series/afin/{tmdb_id}-1.mkv"))
    await sesion.flush()
    return fila


async def test_generar_cruce_titulo_parcial_completable(sesion, catalogo_falso):
    await _obra_bd(sesion)
    suya = await _serie_parcial_bd(sesion)
    await generar_recomendaciones(sesion, catalogo_falso)
    await sesion.commit()
    items = [i for i in await _items_generados(sesion) if i["tmdb_id"] == 2000]
    assert len(items) == 1
    item = items[0]
    assert item["estado"] == "parcial"
    assert item["obra_id"] == suya.id
    assert item["completar_tmdb_id"] == 2001
    assert item["faltan_emitidos"] == 2
    assert item["faltan_temporadas"] == [1]


# --- API -----------------------------------------------------------------------

def _item(tmdb_id, titulo):
    return {"tmdb_id": tmdb_id, "tipo": "serie", "titulo": titulo, "titulo_original": titulo,
            "anio": 1990, "sinopsis": None, "poster": None, "fondo": None, "popularidad": 10.0,
            "nota": 8.0, "anime": False, "en_biblioteca": False, "obra_id": None,
            "estado": "no_disponible", "motivo": "Porque tienes El inspector Gadget"}


async def test_api_recomendaciones_filtra_biblioteca(admin, sesion):
    await _obra_bd(sesion)
    sesion.add(Ajuste(clave="recomendaciones.v1", valor={
        "generado_en": "2026-12-21T00:00:00+00:00", "perfil": {"series": 1},
        "secciones": [{"id": "rec_porque", "titulo": "Porque tienes El inspector Gadget", "fija": True,
                       "items": [_item(1000, "El inspector Gadget"), _item(2000, "Serie afín")]}],
    }))
    await sesion.commit()
    r = await admin.get("/api/v1/catalogo/recomendaciones")
    assert r.status_code == 200, r.text
    datos = r.json()
    assert datos["perfil"] == {"series": 1}
    items = datos["secciones"][0]["items"]
    assert [i["tmdb_id"] for i in items] == [2000]  # la 1000 ya está en la biblioteca
    assert items[0]["motivo"].startswith("Porque tienes")


async def test_api_refrescar_encola(admin, sesion):
    r = await admin.post("/api/v1/catalogo/recomendaciones/refrescar")
    assert r.status_code == 202, r.text
    trabajos = (await sesion.execute(
        select(Trabajo).where(Trabajo.tipo == "catalogo.recomendaciones"))).scalars().all()
    assert len(trabajos) == 1


async def _instantanea(sesion, items):
    sesion.add(Ajuste(clave="recomendaciones.v1", valor={
        "generado_en": "2026-12-21T00:00:00+00:00", "perfil": {"series": 1},
        "secciones": [{"id": "rec_series", "titulo": "Series en tu línea", "fija": True, "items": items}],
    }))
    await sesion.commit()


async def _get_items(admin):
    r = await admin.get("/api/v1/catalogo/recomendaciones")
    assert r.status_code == 200, r.text
    return [i for s in r.json()["secciones"] for i in s["items"]]


async def test_api_parcial_mismo_id_se_queda(admin, sesion):
    # Su serie (id 1000) está a medias: la tarjeta ya no se retira, se
    # queda como parcial con lo que falta y sus temporadas.
    await _serie_parcial_bd(sesion, tmdb_id=1000, titulo="El inspector Gadget")
    await _instantanea(sesion, [_item(1000, "El inspector Gadget"), _item(2000, "Serie afín")])
    items = await _get_items(admin)
    gadget = next(i for i in items if i["tmdb_id"] == 1000)
    assert gadget["estado"] == "parcial"
    assert gadget["faltan_emitidos"] == 2
    assert gadget["faltan_temporadas"] == [1]
    assert gadget["completar_tmdb_id"] is None


async def test_api_cruce_titulo_misma_edicion_excluye(admin, sesion):
    await _obra_afin_bd(sesion, anio=1990)  # su edición (2001) es la misma que la candidata
    await _instantanea(sesion, [_item(2000, "Serie afín")])
    assert await _get_items(admin) == []


async def test_api_cruce_titulo_otra_edicion_distintivo(admin, sesion):
    await _obra_afin_bd(sesion, anio=1985)
    await _instantanea(sesion, [_item(2000, "Serie afín")])
    items = await _get_items(admin)
    assert len(items) == 1
    assert items[0]["otra_edicion_anio"] == 1985
    assert items[0]["estado"] == "no_disponible"


async def test_api_cruce_titulo_parcial_por_alias(admin, sesion):
    # Caso Doraemon: su serie a medias se llama «Doraemon» y la candidata
    # (otra edición) casa solo por el alias «Doraemon, el gato cósmico».
    suya = await _serie_parcial_bd(sesion, tmdb_id=57911, titulo="Doraemon")
    sesion.add(m.Alias(obra_id=suya.id, titulo="Doraemon, el gato cósmico",
                       titulo_normalizado="doraemon el gato cosmico",
                       idioma="es", origen="tmdb_alternativo"))
    await sesion.commit()
    item = _item(65733, "Doraemon, el gato cósmico")
    item["anio"] = 2005
    await _instantanea(sesion, [item])
    items = await _get_items(admin)
    assert len(items) == 1
    doraemon = items[0]
    assert doraemon["estado"] == "parcial"
    assert doraemon["obra_id"] == suya.id
    assert doraemon["completar_tmdb_id"] == 57911
    assert doraemon["faltan_emitidos"] == 2
    assert doraemon["faltan_temporadas"] == [1]
