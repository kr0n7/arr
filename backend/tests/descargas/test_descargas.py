import base64
import json
import os

import httpx
import pytest

from ecoarr.descargas.importacion import (
    DestinoObra, ErrorImportacion, MapeoRutas, importar, ruta_destino,
)
from ecoarr.descargas.seed import ReglaSeed, puede_quitarse
from ecoarr.descargas.seguimiento import siguiente_paso
from ecoarr.descargas.transmission import Torrent, Transmission


class RPCFalso:
    def __init__(self):
        self.cuerpos = []

    def __call__(self, req: httpx.Request):
        if req.headers.get("x-transmission-session-id") != "SID":
            return httpx.Response(409, headers={"X-Transmission-Session-Id": "SID"})
        c = json.loads(req.content)
        self.cuerpos.append(c)
        if c["method"] == "torrent-add":
            return httpx.Response(200, json={"result": "success", "arguments": {
                "torrent-added": {"hashString": "ABCDEF", "id": 1, "name": "x"}}})
        if c["method"] == "torrent-get":
            return httpx.Response(200, json={"result": "success", "arguments": {"torrents": [{
                "id": 1, "hashString": "abcdef", "name": "x", "status": 6, "percentDone": 1.0,
                "uploadRatio": 1.2, "secondsSeeding": 10, "downloadDir": "/volume1/plex/downloads",
                "labels": ["ecoarr"], "error": 0, "errorString": "", "files": [{"name": "x/a.mkv", "length": 5}]}]}})
        return httpx.Response(200, json={"result": "success", "arguments": {}})


async def test_transmission_session_id_y_etiqueta():
    rpc = RPCFalso()
    t = Transmission("http://nas:9091/transmission/rpc", "u", "p", transporte=httpx.MockTransport(rpc))
    h, dup = await t.anadir(torrent=b"d4:infoe", carpeta="/volume1/plex/downloads")
    assert (h, dup) == ("abcdef", False)
    args = rpc.cuerpos[0]["arguments"]
    assert base64.b64decode(args["metainfo"]) == b"d4:infoe" and args["labels"] == ["ecoarr"]
    (tor,) = await t.torrents(["abcdef"])
    assert tor.terminado and tor.estado == "sembrando" and tor.ficheros[0]["nombre"] == "x/a.mkv"


def _t(**kw):
    base = dict(id=1, hash="h", nombre="n", estado="descargando", progreso=0.5, ratio=0.0,
                segundos_seed=0, carpeta="/d", etiquetas=["ecoarr"], terminado=False)
    base.update(kw)
    return Torrent(**base)


def test_maquina_de_estados():
    r = ReglaSeed(ratio_minimo=1.0, segundos_minimos=86400)
    assert siguiente_paso("encolada", _t(), r).estado == "descargando"
    assert siguiente_paso("descargando", None, r).estado == "fallida"
    p = siguiente_paso("descargando", _t(terminado=True, progreso=1.0), r)
    assert (p.estado, p.accion) == ("sembrando", "importar")
    assert siguiente_paso("importada", _t(terminado=True, ratio=0.2), r).accion is None
    p = siguiente_paso("importada", _t(terminado=True, ratio=1.5), r)
    assert (p.estado, p.accion) == ("eliminada", "quitar")
    # mínimo del tracker (4 días) manda aunque el ratio se cumpla
    assert siguiente_paso("importada", _t(terminado=True, ratio=3, segundos_seed=3600), r, 345600).accion is None
    # lo que no lleva la etiqueta ecoarr no se quita
    assert siguiente_paso("importada", _t(terminado=True, ratio=3, etiquetas=["manual"]), r).accion is None


def test_seed():
    assert not puede_quitarse(0.5, 100, ReglaSeed())
    assert puede_quitarse(1.0, 100, ReglaSeed())
    assert not puede_quitarse(1.0, 100, ReglaSeed(basta_una=False))


def _video(p, tam=60 * 1024**2):
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "wb") as f:
        f.truncate(tam)
    return p


def test_importar_pelicula_hardlink(tmp_path):
    dl = tmp_path / "downloads" / "Peli.2020.1080p"
    v = _video(dl / "Peli.2020.1080p.mkv")
    _video(dl / "sample.mkv")
    (dl / "Peli.2020.1080p.es.srt").write_text("1")
    obra = DestinoObra("pelicula", str(tmp_path / "Peliculas"), "Peli: la vuelta", 2020, 555)
    (imp,) = importar(dl, obra, "Bluray-1080p", lambda n: ([], []))
    assert imp.destino == tmp_path / "Peliculas/Peli la vuelta (2020) {tmdb-555}/Peli la vuelta (2020) [Bluray-1080p].mkv"
    assert os.stat(imp.destino).st_ino == os.stat(v).st_ino
    assert imp.destino.with_name(imp.destino.stem + ".es.srt").exists()
    # repetir es idempotente
    (imp2,) = importar(dl, obra, "Bluray-1080p", lambda n: ([], []))
    assert imp2.ya_existia


def test_importar_pack_serie(tmp_path):
    dl = tmp_path / "dl" / "Serie T1"
    for e in (1, 2, 3):
        _video(dl / f"Serie.S01E0{e}.mkv")
    obra = DestinoObra("serie", str(tmp_path / "Series"), "Serie", 1990, 77, temporada=1, episodios=[2, 3])

    def parsear(n):
        import re
        m = re.search(r"S(\d+)E(\d+)", n)
        return [int(m[1])], [int(m[2])]

    hechos = importar(dl, obra, "", parsear)
    assert sorted(h.episodio for h in hechos) == [2, 3]
    assert hechos[0].destino.parent == tmp_path / "Series/Serie (1990) {tmdb-77}/Season 01"


def test_pelicula_con_varios_videos_va_a_manual(tmp_path):
    dl = tmp_path / "dl"
    _video(dl / "a.mkv"); _video(dl / "b.mkv")
    with pytest.raises(ErrorImportacion):
        importar(dl, DestinoObra("pelicula", str(tmp_path), "X", 2000, 1), "", lambda n: ([], []))


def test_mapeo_rutas():
    m = MapeoRutas("/volume1/plex", "/media")
    assert str(m.a_local("/volume1/plex/downloads/x")) == "/media/downloads/x"


def test_subs_con_corchetes_en_el_nombre(tmp_path):
    dl = tmp_path / "dl" / "[SubsPlease] Peli (1080p)"
    _video(dl / "[SubsPlease] Peli (1080p).mkv")
    (dl / "[SubsPlease] Peli (1080p).es.ass").write_text("1")
    obra = DestinoObra("pelicula", str(tmp_path / "Peliculas"), "Peli", 2021, 9)
    (imp,) = importar(dl, obra, "", lambda n: ([], []))
    assert imp.destino.with_name(imp.destino.stem + ".es.ass").exists()


def test_carpeta_existente_de_la_obra():
    from ecoarr.descargas.importacion import carpeta_existente

    rutas = ["/v/Series/Boticaria/Season 01/a.mkv", "/v/Series/Boticaria/Season 02/b.mkv", "/v/Otra/x.mkv"]
    assert carpeta_existente("/v/Series", rutas) == "Boticaria"
    assert carpeta_existente("/v/Series", []) is None
    d = DestinoObra("serie", "/v/Series", "Los diarios de la boticaria", 2023, 220542, 1, [3], "Boticaria")
    assert str(ruta_destino(d, ".mkv", "WEBDL-1080p", 1, 3)).startswith("/v/Series/Boticaria/Season 01/")


async def test_sin_cliente_ni_config_y_categorias_por_defecto(sesion, monkeypatch):
    from ecoarr.descargas import clientes
    from ecoarr.indexadores import motor

    monkeypatch.setattr(clientes, "_opcional", lambda clave: None)
    with pytest.raises(clientes.SinCliente):
        await clientes.abrir(sesion)
    assert await motor.categoria_descarga(sesion, "pelicula") == ("/volume1/plex/downloads/radarr", "radarr")
    assert await motor.categoria_descarga(sesion, "serie") == ("/volume1/plex/downloads/sonarr", "sonarr")


async def test_cliente_preferido_por_prioridad_y_respaldo_de_config(sesion, monkeypatch):
    from ecoarr.descargas import clientes
    from ecoarr.descargas.qbittorrent import QBittorrent
    from ecoarr.models import ClienteDescarga

    monkeypatch.setattr(clientes, "_opcional", lambda clave: "http://cfg:9091/transmission/rpc"
                        if clave == "transmission.url" else None)
    c, cid = await clientes.abrir(sesion)
    assert isinstance(c, Transmission) and cid is None and c.url == "http://cfg:9091/transmission/rpc"
    await c.cerrar()
    a = ClienteDescarga(nombre="A", tipo="transmission", url="http://a:9091/transmission/rpc", prioridad=2)
    b = ClienteDescarga(nombre="B", tipo="qbittorrent", url="http://b:8080", prioridad=1)
    off = ClienteDescarga(nombre="Off", tipo="transmission", url="http://off:9091/transmission/rpc", prioridad=0,
                          activo=False)
    sesion.add_all([a, b, off])
    await sesion.flush()
    c, cid = await clientes.abrir(sesion)
    assert isinstance(c, QBittorrent) and cid == b.id
    await c.cerrar()
    c, cid = await clientes.abrir(sesion, a.id)  # una descarga se sigue en su cliente
    assert isinstance(c, Transmission) and cid == a.id
    await c.cerrar()
    c, cid = await clientes.abrir(sesion, off.id)  # aunque esté inactivo para descargas nuevas
    assert cid == off.id
    await c.cerrar()
    c, cid = await clientes.abrir(sesion, 9999)  # borrado: el preferido
    assert cid == b.id
    await c.cerrar()


def _torrent_bencode() -> bytes:
    return b"d8:announce3:url4:infod6:lengthi5e4:name5:x.mkv12:piece lengthi16384e6:pieces0:ee"


async def test_qbittorrent_login_anadir_y_estado():
    import hashlib

    from ecoarr.descargas.qbittorrent import QBittorrent, hash_magnet, infohash

    tor = _torrent_bencode()
    h = hashlib.sha1(b"d6:lengthi5e4:name5:x.mkv12:piece lengthi16384e6:pieces0:e").hexdigest()
    assert infohash(tor) == h
    assert hash_magnet("magnet:?xt=urn:btih:" + h.upper() + "&dn=x") == h
    vistos, anadidos = [], []

    def api(req: httpx.Request):
        ruta = req.url.path
        vistos.append(ruta)
        if ruta == "/api/v2/auth/login":
            ok = b"password=pw" in req.content
            return httpx.Response(200, text="Ok." if ok else "Fails.", headers={"set-cookie": "SID=1; path=/"})
        if req.headers.get("cookie") != "SID=1":
            return httpx.Response(403)
        if ruta == "/api/v2/app/version":
            return httpx.Response(200, text="v5.0.0")
        if ruta == "/api/v2/app/webapiVersion":
            return httpx.Response(200, text="2.11")
        if ruta == "/api/v2/torrents/info":
            return httpx.Response(200, json=[{
                "hash": h, "name": "x.mkv", "state": "uploading", "progress": 1.0, "ratio": 1.5,
                "seeding_time": 60, "save_path": "/descargas/", "tags": "ecoarr, sonarr"}] if anadidos else [])
        if ruta == "/api/v2/torrents/add":
            anadidos.append(req.content)
            return httpx.Response(200, text="Ok.")
        return httpx.Response(200, text="")

    q = QBittorrent("http://qb:8080/", "u", "pw", transporte=httpx.MockTransport(api))
    assert await q.version() == "v5.0.0 (api 2.11)"
    assert await q.anadir(torrent=tor, carpeta="/descargas", etiquetas=["ecoarr", "sonarr"]) == (h, False)
    assert b"ecoarr,sonarr" in anadidos[0] and b"/descargas" in anadidos[0]
    assert await q.anadir(torrent=tor) == (h, True)  # ya estaba: no se vuelve a añadir
    assert len(anadidos) == 1
    (t,) = await q.torrents([h])
    assert (t.estado, t.terminado, t.carpeta, t.etiquetas) == ("sembrando", True, "/descargas", ["ecoarr", "sonarr"])
    await q.cerrar()
    malo = QBittorrent("http://qb:8080", "u", "mal", transporte=httpx.MockTransport(api))
    with pytest.raises(Exception, match="rechazadas"):
        await malo.version()
    await malo.cerrar()


def test_ajena_nunca_se_quita_y_no_se_borra_fuera_de_downloads():
    from ecoarr.descargas.importacion import dentro_de

    t = Torrent(id=1, hash="h", nombre="x", estado="sembrando", progreso=1.0, ratio=9.0, segundos_seed=10**8,
                carpeta="/volume1/plex/downloads/radarr", etiquetas=["ecoarr"], terminado=True)
    assert siguiente_paso("importada", t, ReglaSeed()).accion == "quitar"
    assert siguiente_paso("importada", t, ReglaSeed(), propia=False).accion is None
    assert dentro_de("/volume1/plex/downloads/radarr", "/volume1/plex/downloads")
    assert dentro_de("/volume1/plex/downloads", "/volume1/plex/downloads/")
    assert not dentro_de("/volume1/plex/Peliculas/Disney", "/volume1/plex/downloads")
    assert not dentro_de("/volume1/plex/downloads/../Peliculas", "/volume1/plex/downloads")
    assert not dentro_de("/volume1/plex/downloads2", "/volume1/plex/downloads")


def test_ruta_para_plex():
    from ecoarr.descargas.plex import ruta_para_plex

    rutas = {"local": "/volume1/plex", "remota": "/data"}
    assert ruta_para_plex("/volume1/plex/Series/Boticaria/Season 01", rutas) == "/data/Series/Boticaria/Season 01"
    assert ruta_para_plex("/volume1/plex", rutas) == "/data"
    assert ruta_para_plex("/volume1/plexotro/x", rutas) == "/volume1/plexotro/x"
    assert ruta_para_plex("/volume1/plex/Peliculas/X", None) == "/volume1/plex/Peliculas/X"


def test_importar_serie_con_mapa_casa_en_tmdb_y_nombra_en_oficial(tmp_path):
    """Boticaria: el fichero «S03E06» es el episodio TMDB S01E54 y se guarda como Season 03/S03E06."""
    from ecoarr.catalogo.numeracion import MapaTemporadas
    from ecoarr.catalogo.parser import parsear_release
    from ecoarr.descargas.importacion import DestinoObra, importar
    from ecoarr.indexadores.numeracion_obra import Numeracion

    num = Numeracion.desde(MapaTemporadas.desde_texto("1: 1-24\n2: 25-48\n3: 49-"), [(1, n) for n in range(1, 61)])
    descarga = tmp_path / "dl" / "Boticaria S03E06 1080p"
    descarga.mkdir(parents=True)
    with open(descarga / "Los diarios de la boticaria S03E06 1080p.mkv", "wb") as fh:
        fh.truncate(60 * 1024**2)
    destino = DestinoObra("serie", str(tmp_path / "Series"), "Los diarios de la boticaria", 2023, 220542,
                          temporada=1, episodios=[54])

    def parsear(nombre):
        i = num.a_tmdb(parsear_release(nombre))
        return i.temporadas, i.episodios

    [h] = importar(descarga, destino, "WEBDL-1080p", parsear, oficial=num.oficial)
    assert (h.temporada, h.episodio) == (1, 54)
    assert h.destino.parent.name == "Season 03" and "S03E06" in h.destino.name


def test_carpeta_de_temporada_respeta_lo_que_hay_en_disco(tmp_path):
    from ecoarr.descargas.importacion import carpeta_temporada

    serie = tmp_path / "Boticaria"
    (serie / "Season 3").mkdir(parents=True)
    (serie / "Season 1").mkdir()
    assert carpeta_temporada(serie, 3, "Season 03") == "Season 3"      # la existente
    assert carpeta_temporada(serie, 4, "Season 04") == "Season 4"      # misma convención, sin ceros
    otra = tmp_path / "Otra"
    (otra / "Temporada 01").mkdir(parents=True)
    assert carpeta_temporada(otra, 2, "Season 02") == "Temporada 02"
    (otra / "Specials").mkdir()
    assert carpeta_temporada(otra, 0, "Season 00") == "Specials"
    plana = tmp_path / "Plana"
    plana.mkdir()
    (plana / "Plana S01E01.mkv").write_bytes(b"x")
    assert carpeta_temporada(plana, 1, "Season 01") is None              # vídeos sueltos: al lado
    assert carpeta_temporada(tmp_path / "Nueva", 1, "Season 01") == "Season 01"


def test_importar_reutiliza_season_3_de_sonarr(tmp_path):
    from ecoarr.catalogo.numeracion import MapaTemporadas
    from ecoarr.catalogo.parser import parsear_release
    from ecoarr.descargas.importacion import DestinoObra, importar
    from ecoarr.indexadores.numeracion_obra import Numeracion

    num = Numeracion.desde(MapaTemporadas.desde_texto("1: 1-24\n2: 25-48\n3: 49-"), [(1, n) for n in range(1, 61)])
    serie = tmp_path / "Series" / "Los diarios de la boticaria (2023)"
    (serie / "Season 3").mkdir(parents=True)
    (serie / "Los diarios de la boticaria - S03E01.mkv").write_bytes(b"x")
    descarga = tmp_path / "dl" / "Boticaria S03E06"
    descarga.mkdir(parents=True)
    with open(descarga / "Los diarios de la boticaria S03E06 1080p.mkv", "wb") as fh:
        fh.truncate(60 * 1024**2)
    destino = DestinoObra("serie", str(tmp_path / "Series"), "Los diarios de la boticaria", 2023, 220542,
                          temporada=1, episodios=[54], carpeta="Los diarios de la boticaria (2023)")

    def parsear(nombre):
        i = num.a_tmdb(parsear_release(nombre))
        return i.temporadas, i.episodios

    [h] = importar(descarga, destino, "", parsear, oficial=num.oficial)
    assert h.destino.parent == serie / "Season 3" and "S03E06" in h.destino.name
