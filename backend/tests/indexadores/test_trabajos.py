"""Integración con Postgres: peticiones.procesar y descargas.seguimiento sin red."""
import json

import httpx
import pytest
from sqlalchemy import select

from sparrow import db, secretos
from sparrow.indexadores import servicio
from sparrow.jobs.cola import Contexto
from sparrow.models import Ajuste, Alias, Cliente, Descarga, Fichero, Indexador, Llamada, Obra, Peticion, Presupuesto, Release
from sparrow.models.sistema import Trabajo

UA = "Prowlarr/2.0.0.0 (alpine 3.22.0)"


def _ctx(tipo):
    return Contexto(trabajo_id=1, tipo=tipo, intento=1, _fabrica=db.fabrica())


class Red:
    """HD-Olimpo + Transmission simulados."""

    def __init__(self, nombre_release, carpeta="/volume1/plex/downloads"):
        self.nombre = nombre_release
        self.carpeta = carpeta
        self.peticiones: list[httpx.Request] = []
        self.terminado = False
        self.tamano = 8 * 1024**3

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.peticiones.append(req)
        if req.url.host == "hd-olimpo.club":
            if req.url.path.startswith("/api/torrents/filter"):
                return httpx.Response(200, json={"data": [{"attributes": {
                    "name": self.nombre, "num_file": 2, "files": [], "size": self.tamano, "seeders": 9,
                    "leechers": 0, "times_completed": 3, "created_at": "2026-12-01T00:00:00Z",
                    "download_link": "https://hd-olimpo.club/torrent/download/7.k", "details_link": "https://hd-olimpo.club/torrents/7",
                    "category_id": 1, "tmdb_id": 27205, "freeleech": "0%"}}]})
            return httpx.Response(200, content=b"d8:announce3:urle")
        if req.headers.get("x-transmission-session-id") != "S":
            return httpx.Response(409, headers={"X-Transmission-Session-Id": "S"})
        c = json.loads(req.content)
        if c["method"] == "torrent-add":
            return httpx.Response(200, json={"result": "success", "arguments": {
                "torrent-added": {"hashString": "AA11", "id": 1, "name": self.nombre}}})
        if c["method"] == "torrent-get":
            return httpx.Response(200, json={"result": "success", "arguments": {"torrents": [{
                "id": 1, "hashString": "aa11", "name": self.nombre, "status": 6 if self.terminado else 4,
                "percentDone": 1.0 if self.terminado else 0.3, "uploadRatio": 0.1, "secondsSeeding": 5,
                "downloadDir": self.carpeta, "labels": ["sparrow"], "error": 0, "errorString": "", "files": []}]}})
        return httpx.Response(200, json={"result": "success", "arguments": {}})


@pytest.fixture
def red(monkeypatch):
    def montar(nombre, carpeta="/volume1/plex/downloads"):
        r = Red(nombre, carpeta)
        monkeypatch.setattr(servicio, "TRANSPORTE", httpx.MockTransport(r))
        monkeypatch.setattr(secretos, "_cache", {
            "hdolimpo": {"token": "T"}, "transmission": {"usuario": "u", "password": "p"}})
        return r
    return montar


async def _datos(s, raiz=None, carpeta="/volume1/plex/downloads"):
    s.add(Cliente(nombre="Transmission", tipo="transmission", url="http://nas:9091/transmission/rpc",
                  secreto_ref="transmission", ajustes={"carpeta": carpeta, "categorias": {
                      "pelicula": {"etiqueta": "radarr", "carpeta": carpeta + "/radarr"}}}))
    obra = Obra(tmdb_id=27205, tipo="pelicula", titulo="Origen", titulo_original="Inception", anio=2010, raiz=raiz)
    obra.alias = [Alias(titulo="Origen", titulo_normalizado="origen", idioma="es", origen="tmdb_titulo"),
                  Alias(titulo="Inception", titulo_normalizado="inception", idioma="en", origen="tmdb_original")]
    s.add(obra)
    idx = Indexador(nombre="HD-Olimpo", tipo="hdolimpo", url_base="https://hd-olimpo.club/", secreto_ref="hdolimpo")
    idx.presupuestos = [Presupuesto(ventana_segundos=86400, max_consultas=300, max_grabs=10, intervalo_min_segundos=0)]
    s.add(idx)
    s.add(Ajuste(clave="indexadores.prowlarr_user_agent", valor=UA))
    await s.flush()
    p = Peticion(obra_id=obra.id, estado="aprobada")
    s.add(p)
    await s.flush()
    ids = (obra.id, idx.id, p.id)
    await s.commit()
    return ids


async def test_procesar_peticion_de_punta_a_punta(sesion, red):
    from sparrow.indexadores.trabajos import procesar

    r = red("Origen (2010) 1080p BluRay x264 Castellano AC3")
    obra_id, idx_id, p_id = await _datos(sesion)
    res = await procesar(_ctx("peticiones.procesar"), {"peticion_id": p_id})
    assert res["enviadas"] == 1, res

    busq = r.peticiones[0]
    assert busq.url.params["tmdbId"] == "27205" and busq.url.params["categories[]"] == "1"
    assert busq.headers["user-agent"] == UA and busq.headers["authorization"] == "Bearer T"

    sesion.expire_all()
    d = (await sesion.execute(select(Descarga))).scalar_one()
    assert (d.hash, d.estado, d.etiqueta, d.indexador_id) == ("aa11", "encolada", "sparrow", idx_id)
    rel = (await sesion.execute(select(Release))).scalar_one()
    assert rel.rechazo is None and rel.parseo["resolucion"] == 1080 and rel.parseo["_seed_minimo"] == 345600
    llamadas = (await sesion.execute(select(Llamada.tipo, Llamada.resultado).order_by(Llamada.id))).all()
    assert llamadas == [("consulta", "ok"), ("grab", "ok")]
    assert (await sesion.get(Peticion, p_id)).estado == "descargando"

    # segunda vez: ya hay descarga activa, ni una consulta más
    n = len(r.peticiones)
    await procesar(_ctx("peticiones.procesar"), {"peticion_id": p_id})
    assert len(r.peticiones) == n


async def test_release_que_no_es_la_obra_no_se_descarga(sesion, red):
    from sparrow.indexadores.trabajos import procesar

    red("Otra Pelicula Distinta (2010) 1080p BluRay Castellano")
    obra_id, idx_id, p_id = await _datos(sesion)
    res = await procesar(_ctx("peticiones.procesar"), {"peticion_id": p_id})
    assert res["enviadas"] == 0 and res["sin_resultado"] == ["pelicula"]
    sesion.expire_all()
    rel = (await sesion.execute(select(Release))).scalar_one()
    assert rel.rechazo.startswith("no coincide")
    assert (await sesion.get(Peticion, p_id)).estado == "buscando"


async def test_seguimiento_importa_con_hardlink(sesion, red, tmp_path):
    from sparrow.descargas.trabajos import seguimiento
    from sparrow.indexadores.trabajos import procesar

    nombre = "Origen (2010) 1080p BluRay x264 Castellano AC3"
    descargas = tmp_path / "downloads"
    video = descargas / nombre / "origen.mkv"
    video.parent.mkdir(parents=True)
    with open(video, "wb") as f:
        f.truncate(60 * 1024**2)
    r = red(nombre, carpeta=str(descargas))
    obra_id, idx_id, p_id = await _datos(sesion, raiz=str(tmp_path / "Peliculas"))
    await procesar(_ctx("peticiones.procesar"), {"peticion_id": p_id})

    await seguimiento(_ctx("descargas.seguimiento"), {})
    sesion.expire_all()
    d = (await sesion.execute(select(Descarga))).scalar_one()
    assert d.estado == "descargando" and d.progreso == pytest.approx(0.3)

    r.terminado = True
    res = await seguimiento(_ctx("descargas.seguimiento"), {})
    assert res["importadas"] == 1
    sesion.expire_all()
    f = (await sesion.execute(select(Fichero))).scalar_one()
    assert f.ruta == str(tmp_path / "Peliculas/Origen (2010) {tmdb-27205}/Origen (2010) [Bluray-1080p].mkv")
    assert f.inodo == video.stat().st_ino
    assert (await sesion.get(Peticion, p_id)).estado == "disponible"
    assert (await sesion.execute(select(Trabajo.tipo))).scalars().all() == ["subtitulos.buscar"]


class RedDuplicado(Red):
    """Transmission ya tiene el torrent (de Javi, sembrando desde la biblioteca)."""

    def __call__(self, req):
        if req.url.host != "hd-olimpo.club" and req.headers.get("x-transmission-session-id") == "S":
            c = json.loads(req.content)
            self.peticiones.append(req)
            if c["method"] == "torrent-add":
                return httpx.Response(200, json={"result": "success", "arguments": {
                    "torrent-duplicate": {"hashString": "AA11", "id": 1, "name": self.nombre}}})
            if c["method"] == "torrent-get":
                return httpx.Response(200, json={"result": "success", "arguments": {"torrents": [{
                    "id": 1, "hashString": "aa11", "name": self.nombre, "status": 6, "percentDone": 1.0,
                    "uploadRatio": 50.0, "secondsSeeding": 10**8, "downloadDir": self.carpeta,
                    "labels": [], "error": 0, "errorString": "", "files": []}]}})
        return super().__call__(req)


async def test_torrent_duplicado_es_ajeno_y_nunca_se_quita(sesion, monkeypatch, tmp_path):
    from sparrow.descargas.trabajos import seguimiento
    from sparrow.indexadores.trabajos import procesar

    nombre = "Origen (2010) 1080p BluRay x264 Castellano AC3"
    disney = tmp_path / "Peliculas" / "Disney"
    video = disney / nombre / "origen.mkv"
    video.parent.mkdir(parents=True)
    with open(video, "wb") as f:
        f.truncate(60 * 1024**2)
    r = RedDuplicado(nombre, carpeta=str(disney))
    monkeypatch.setattr(servicio, "TRANSPORTE", httpx.MockTransport(r))
    monkeypatch.setattr(secretos, "_cache", {"hdolimpo": {"token": "T"}})
    obra_id, idx_id, p_id = await _datos(sesion, raiz=str(tmp_path / "Peliculas"), carpeta=str(tmp_path / "downloads"))
    await procesar(_ctx("peticiones.procesar"), {"peticion_id": p_id})
    sesion.expire_all()
    d = (await sesion.execute(select(Descarga))).scalar_one()
    assert d.propia is False and d.etiqueta is None

    for _ in range(3):  # seed sobradísimo: aun así, nada de torrent-remove
        await seguimiento(_ctx("descargas.seguimiento"), {})
    metodos = [json.loads(q.content)["method"] for q in r.peticiones if q.url.host != "hd-olimpo.club"]
    assert "torrent-remove" not in metodos
    sesion.expire_all()
    d = (await sesion.execute(select(Descarga))).scalar_one()
    assert d.estado == "importada"
    f = (await sesion.execute(select(Fichero))).scalar_one()
    assert f.ruta == str(video) and f.inodo == video.stat().st_ino  # registrado en su sitio, sin hardlink
    assert video.stat().st_nlink == 1
    assert (await sesion.get(Peticion, p_id)).estado == "disponible"


async def test_peticion_de_episodios_sueltos_solo_busca_esos(sesion, red):
    """Petición con episodios (numeración TMDB): el motor no intenta el resto de la temporada."""
    from datetime import date

    from sparrow.indexadores.trabajos import procesar
    from sparrow.models import Episodio, PeticionEpisodio, PeticionTemporada, Temporada

    red("Otra Cosa S05E09 1080p WEB-DL Castellano")  # nada casa: queda en sin_resultado
    obra = Obra(tmdb_id=1399, tipo="serie", titulo="Juego de tronos", titulo_original="Game of Thrones", anio=2011)
    obra.alias = [Alias(titulo="Juego de tronos", titulo_normalizado="juego de tronos", idioma="es", origen="tmdb_titulo")]
    sesion.add(obra)
    idx = Indexador(nombre="HD-Olimpo", tipo="hdolimpo", url_base="https://hd-olimpo.club/", secreto_ref="hdolimpo")
    idx.presupuestos = [Presupuesto(ventana_segundos=86400, max_consultas=300, max_grabs=10, intervalo_min_segundos=0)]
    sesion.add_all([idx, Ajuste(clave="indexadores.prowlarr_user_agent", valor=UA),
                    Cliente(nombre="Transmission", tipo="transmission", url="http://nas:9091/transmission/rpc")])
    await sesion.flush()
    t = Temporada(obra_id=obra.id, numero=1)
    sesion.add(t)
    await sesion.flush()
    sesion.add_all([Episodio(obra_id=obra.id, temporada_id=t.id, numero=n, fecha_emision=date(2011, 4, n))
                    for n in (1, 2, 3)])
    p = Peticion(obra_id=obra.id, estado="aprobada")
    p.temporadas = [PeticionTemporada(numero=1)]
    p.episodios = [PeticionEpisodio(temporada=1, numero=2)]
    sesion.add(p)
    await sesion.commit()
    res = await procesar(_ctx("peticiones.procesar"), {"peticion_id": p.id})
    assert res["enviadas"] == 0 and res["sin_resultado"] == ["S01E02"], res


async def test_serie_con_mapa_busca_y_casa_con_la_temporada_oficial(sesion, red):
    """Boticaria: TMDB S01E54 se pide a HD-Olimpo como temporada 3 y casa con «S03E06»."""
    from datetime import date

    from sparrow.catalogo.numeracion import MapaTemporadas
    from sparrow.indexadores.trabajos import procesar
    from sparrow.models import Episodio, PeticionEpisodio, PeticionTemporada, Temporada

    r = red("Los diarios de la boticaria S03E06 1080p WEB-DL Castellano [HDO]")
    r.tamano = 1024**3  # un episodio de 24 min
    obra = Obra(tmdb_id=220542, tipo="serie", titulo="Los diarios de la boticaria", titulo_original="Kusuriya no Hitorigoto",
                anio=2023, mapa_temporadas=MapaTemporadas.desde_texto("1: 1-24\n2: 25-48\n3: 49-").model_dump())
    obra.alias = [Alias(titulo="Los diarios de la boticaria", titulo_normalizado="los diarios de la boticaria",
                        idioma="es", origen="tmdb_titulo")]
    sesion.add(obra)
    idx = Indexador(nombre="HD-Olimpo", tipo="hdolimpo", url_base="https://hd-olimpo.club/", secreto_ref="hdolimpo")
    idx.presupuestos = [Presupuesto(ventana_segundos=86400, max_consultas=300, max_grabs=10, intervalo_min_segundos=0)]
    sesion.add_all([idx, Ajuste(clave="indexadores.prowlarr_user_agent", valor=UA),
                    Cliente(nombre="Transmission", tipo="transmission", url="http://nas:9091/transmission/rpc")])
    await sesion.flush()
    t = Temporada(obra_id=obra.id, numero=1)
    sesion.add(t)
    await sesion.flush()
    eps = {n: Episodio(obra_id=obra.id, temporada_id=t.id, numero=n, fecha_emision=date(2024, 1, 1)) for n in range(1, 61)}
    sesion.add_all(eps.values())
    p = Peticion(obra_id=obra.id, estado="aprobada")
    p.temporadas = [PeticionTemporada(numero=1)]
    p.episodios = [PeticionEpisodio(temporada=1, numero=54)]
    sesion.add(p)
    await sesion.commit()
    ep54 = eps[54].id

    res = await procesar(_ctx("peticiones.procesar"), {"peticion_id": p.id})
    assert res["enviadas"] == 1, res
    busq = r.peticiones[0]
    assert busq.url.params["seasonNumber"] == "3"
    sesion.expire_all()
    d = (await sesion.execute(select(Descarga))).scalar_one()
    assert d.episodio_id == ep54
    rel = (await sesion.execute(select(Release).where(Release.rechazo.is_(None)))).scalar_one()
    assert rel.parseo["temporadas"] == [1] and rel.parseo["episodios"] == [54]
    assert rel.parseo["_oficial"]["temporadas"] == [3]
