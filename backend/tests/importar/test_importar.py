"""Importador contra BBDD SQLite con el esquema real (mínimo) de Sonarr 4, Radarr 7,
Prowlarr 3 y Seerr 3, Postgres de pruebas y TMDB simulado."""
import json
import os
import sqlite3
import stat
import tomllib

import httpx
import pytest
from sqlalchemy import func, select

from sparrow import db
from sparrow.catalogo.servicio import AliasEnMemoria, Catalogo
from sparrow.catalogo.tmdb import URL_BASE, ClienteTMDB
from sparrow.importar import Importador, Opciones, fusionar_secretos, resumen
from sparrow.importar.fuentes import calidad, CALIDADES_SONARR, idiomas, leer_grabs, segundos
from sparrow.importar.nucleo import mapear, tmdb_de_carpeta
from sparrow.models import Cliente, Descarga, Episodio, Fichero, Indexador, Obra, Peticion, Temporada, Usuario

from ..catalogo.conftest import FalsoTMDB

class TMDB(FalsoTMDB):
    def __call__(self, request):
        ruta = request.url.path.removeprefix("/3")
        if ruta == "/find/425939":
            self.llamadas.append(request)
            return httpx.Response(200, json={"movie_results": [], "tv_results": [{"id": 220542, "name": "x"}]})
        if ruta.startswith("/find/"):
            self.llamadas.append(request)
            return httpx.Response(200, json={"movie_results": [], "tv_results": []})
        return super().__call__(request)


@pytest.fixture
def cat():
    falso = TMDB()
    cliente = ClienteTMDB("tok", cliente=httpx.AsyncClient(base_url=URL_BASE, transport=httpx.MockTransport(falso)),
                          por_segundo=1000)
    c = Catalogo(cliente, AliasEnMemoria())
    c.falso = falso
    return c


def _sqlite(ruta, esquema: str, filas: list[tuple[str, list[tuple]]]):
    c = sqlite3.connect(ruta)
    c.executescript(esquema)
    for sql, valores in filas:
        c.executemany(sql, valores)
    c.commit()
    c.close()


def _video(raiz, rel, tam=1234):
    p = raiz / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"0" * tam)
    return p


@pytest.fixture
def stack(tmp_path):
    plex = tmp_path / "plex"
    _video(plex, "Peliculas/El senor (2001) {tmdb-120}/El senor (2001).mkv")
    _video(plex, "Anime/Series/Boticaria/Season 01/S01E01.mkv")
    _video(plex, "Anime/Series/Boticaria/Season 02/S02E01.mkv")
    _video(plex, "Anime/Series/Boticaria/Season 03/S03E01.mkv")
    q = json.dumps({"quality": 7, "revision": {"version": 1}})
    mi = json.dumps({"audioLanguages": ["spa", "jpn"], "subtitles": "spa/eng", "runTime": "00:24:00"})

    radarr = tmp_path / "radarr.db"
    _sqlite(radarr, """
        CREATE TABLE MovieMetadata (Id INTEGER PRIMARY KEY, TmdbId INTEGER, ImdbId TEXT, Title TEXT, Year INTEGER);
        CREATE TABLE Movies (Id INTEGER PRIMARY KEY, Path TEXT, Monitored INTEGER, MovieFileId INTEGER,
                             MovieMetadataId INTEGER);
        CREATE TABLE MovieFiles (Id INTEGER PRIMARY KEY, MovieId INTEGER, RelativePath TEXT, Size INTEGER,
                                 Quality TEXT, MediaInfo TEXT);
        CREATE TABLE History (Id INTEGER PRIMARY KEY, MovieId INTEGER, SourceTitle TEXT, Date TEXT,
                              EventType INTEGER, DownloadId TEXT);
        CREATE TABLE DownloadClients (Id INTEGER PRIMARY KEY, Enable INTEGER, Name TEXT, Implementation TEXT,
                                      Settings TEXT, Priority INTEGER);
        CREATE TABLE RemotePathMappings (Id INTEGER PRIMARY KEY, Host TEXT, RemotePath TEXT, LocalPath TEXT);
    """, [
        ("INSERT INTO DownloadClients VALUES (?,?,?,?,?,?)", [
            (1, 1, "Transmission", "Transmission", json.dumps({
                "host": "torrent.lan", "port": 9091, "urlBase": "/transmission/", "username": "tu",
                "password": "tp", "movieCategory": "radarr", "movieDirectory": "/downloads/radarr"}), 1),
            (2, 1, "Sab", "Sabnzbd", "{}", 1)]),
        ("INSERT INTO RemotePathMappings VALUES (?,?,?,?)", [(1, "torrent.lan", "/downloads", "/data/downloads")]),
        ("INSERT INTO MovieMetadata VALUES (?,?,?,?,?)", [(1, 120, "tt0120737", "The Fellowship", 2001),
                                                          (2, 0, None, "Sin TMDB", 1999)]),
        ("INSERT INTO Movies VALUES (?,?,?,?,?)", [(1, "/data/Peliculas/El senor (2001) {tmdb-120}", 0, 1, 1),
                                                   (2, "/data/Peliculas/Sin TMDB (1999)", 1, 0, 2)]),
        ("INSERT INTO MovieFiles VALUES (?,?,?,?,?,?)", [(1, 1, "El senor (2001).mkv", 999, q, mi)]),
        ("INSERT INTO History VALUES (?,?,?,?,?,?)", [
            (1, 1, "El.Senor.1080p", "2099-01-01 00:00:00", 1, "AAAA"),  # grab en curso
            (2, 1, "Viejo.720p", "2099-01-01 00:00:00", 1, "BBBB"),
            (3, 1, "Viejo.720p", "2099-01-02 00:00:00", 3, "BBBB"),  # ya importado
        ]),
    ])

    sonarr = tmp_path / "sonarr.db"
    temporadas = json.dumps([{"seasonNumber": 0, "monitored": False}, {"seasonNumber": 1, "monitored": True}])
    _sqlite(sonarr, """
        CREATE TABLE Series (Id INTEGER PRIMARY KEY, TvdbId INTEGER, TmdbId INTEGER, ImdbId TEXT, Title TEXT,
                             Year INTEGER, Path TEXT, Monitored INTEGER, SeriesType INTEGER, Seasons TEXT);
        CREATE TABLE Episodes (Id INTEGER PRIMARY KEY, SeriesId INTEGER, SeasonNumber INTEGER, EpisodeNumber INTEGER,
                               AbsoluteEpisodeNumber INTEGER, Monitored INTEGER, EpisodeFileId INTEGER);
        CREATE TABLE EpisodeFiles (Id INTEGER PRIMARY KEY, SeriesId INTEGER, SeasonNumber INTEGER,
                                   RelativePath TEXT, Size INTEGER, Quality TEXT, MediaInfo TEXT);
        CREATE TABLE History (Id INTEGER PRIMARY KEY, EpisodeId INTEGER, SeriesId INTEGER, SourceTitle TEXT,
                              Date TEXT, EventType INTEGER, DownloadId TEXT);
    """, [
        ("INSERT INTO Series VALUES (?,?,?,?,?,?,?,?,?,?)", [
            (1, 425939, 0, None, "Boticaria", 2023, "/data/Anime/Series/Boticaria", 1, 2, temporadas),
            (2, 99999, 0, None, "Ranma", 1989, "/data/Anime/Series/Ranma", 1, 2, "[]"),
        ]),
        ("INSERT INTO Episodes VALUES (?,?,?,?,?,?,?)", [
            (1, 1, 1, 1, 1, 1, 1),   # casa por S/E
            (2, 1, 1, 2, 2, 0, 0),   # no vigilado en Sonarr
            (3, 1, 2, 1, 4, 1, 2),   # temporada oficial 2 → mapa de temporadas (grupo «Seasons»): TMDB S1E3
            (4, 1, 4, 1, 99, 1, 3),  # no existe en TMDB ni en el mapa
        ]),
        ("INSERT INTO EpisodeFiles VALUES (?,?,?,?,?,?,?)", [
            (1, 1, 1, "Season 01/S01E01.mkv", 1, q, mi),
            (2, 1, 2, "Season 02/S02E01.mkv", 1, q, mi),
            (3, 1, 3, "Season 03/S03E01.mkv", 1, q, mi),
        ]),
        ("INSERT INTO History VALUES (?,?,?,?,?,?,?)", [(1, 2, 1, "Boticaria.S01E02", "2099-01-01", 1, "CCCC")]),
    ])

    prowlarr = tmp_path / "prowlarr.db"
    _sqlite(prowlarr, """
        CREATE TABLE Indexers (Id INTEGER PRIMARY KEY, Name TEXT, Implementation TEXT, Settings TEXT,
                               ConfigContract TEXT, Enable INTEGER, Priority INTEGER);
    """, [("INSERT INTO Indexers VALUES (?,?,?,?,?,?,?)", [
        (1, "HD-Olimpo (API)", "Cardigann", json.dumps({
            "definitionFile": "hdolimpo-api", "baseUrl": "https://hd-olimpo.club/",
            "extraFieldData": {"apikey": "TOKEN-HDO", "freeleech": False, "sort": 0, "type": 0},
            "baseSettings": {"queryLimit": 300, "grabLimit": 10, "limitsUnit": 0},
            "torrentBaseSettings": {"seedRatio": 2.0}}), "CardigannSettings", 1, 25),
        (2, "PuntoTorrent", "Cardigann", json.dumps({
            "definitionFile": "puntotorrent", "extraFieldData": {"username": "javi", "password": "p\"ass"},
            "baseSettings": {"queryLimit": 300, "grabLimit": 10, "limitsUnit": 0}}), "CardigannSettings", 1, 25),
        (3, "Otro", "Newznab", "{}", "NewznabSettings", 0, 25),
    ])])

    seerr = tmp_path / "db.sqlite3"
    _sqlite(seerr, """
        CREATE TABLE "user" (id INTEGER PRIMARY KEY, email TEXT, username TEXT, plexUsername TEXT,
                             jellyfinUsername TEXT, permissions INTEGER);
        CREATE TABLE media (id INTEGER PRIMARY KEY, mediaType TEXT, tmdbId INTEGER, tvdbId INTEGER, status INTEGER);
        CREATE TABLE media_request (id INTEGER PRIMARY KEY, status INTEGER, mediaId INTEGER, requestedById INTEGER,
                                    modifiedById INTEGER, createdAt TEXT, updatedAt TEXT, type TEXT, is4k INTEGER);
        CREATE TABLE season_request (id INTEGER PRIMARY KEY, seasonNumber INTEGER, status INTEGER, requestId INTEGER);
    """, [
        ('INSERT INTO "user" VALUES (?,?,?,?,?,?)', [(1, "javucio@x.es", None, "Javucio", None, 2),
                                                     (2, "ana@x.es", None, None, None, 32)]),
        ("INSERT INTO media VALUES (?,?,?,?,?)", [(1, "movie", 120, None, 5), (2, "tv", 220542, 425939, 3)]),
        ("INSERT INTO media_request VALUES (?,?,?,?,?,?,?,?,?)", [
            (1, 2, 1, 2, 1, "2026-11-01 10:00:00", "2026-11-02 10:00:00", "movie", 0),
            (2, 1, 2, 2, None, "2026-12-01 10:00:00", "2026-12-01 10:00:00", "tv", 0),
        ]),
        ("INSERT INTO season_request VALUES (?,?,?,?)", [(1, 1, 1, 2)]),
    ])
    return {"plex": plex, "radarr": radarr, "sonarr": sonarr, "prowlarr": prowlarr, "seerr": seerr,
            "tmp": tmp_path}


def _opciones(st, **kw) -> Opciones:
    base = dict(
        sonarr=st["sonarr"], radarr=st["radarr"], prowlarr=st["prowlarr"], seerr=st["seerr"],
        rutas=[("/data", str(st["plex"]))], secretos_salida=st["tmp"] / "out" / "secretos.toml",
        credenciales_salida=st["tmp"] / "out" / "usuarios.txt", mapa_usuarios={"javucio": "javi"},
        dias_grabs=36500)
    return Opciones(**{**base, **kw})


async def _contar(modelo):
    async with db.fabrica()() as s:
        return (await s.execute(select(func.count()).select_from(modelo))).scalar_one()


async def test_simular_no_guarda_nada(stack, cat):
    async with db.fabrica()() as s:
        inf = await Importador(s, cat, _opciones(stack, simular=True)).ejecutar()
    assert inf.simulado
    assert inf.peliculas["nuevas"] == 1 and inf.series["nuevas"] == 1
    assert inf.secretos == ["cliente_transmission.usuario", "cliente_transmission.password",
                            "hdolimpo.token", "puntotorrent.usuario", "puntotorrent.password"]
    for modelo in (Obra, Fichero, Indexador, Usuario, Peticion, Descarga):
        assert await _contar(modelo) == 0
    assert not (stack["tmp"] / "out").exists()
    texto = resumen(inf)
    assert "SIMULADA" in texto and "TOKEN-HDO" not in texto and "Ranma" in texto


async def test_importacion_completa_e_idempotente(stack, cat):
    async with db.fabrica()() as s:
        inf = await Importador(s, cat, _opciones(stack)).ejecutar()

    # Películas: la de la carpeta {tmdb-120}; la que no tiene TMDB va al informe.
    assert inf.peliculas == {"leidas": 2, "nuevas": 1, "existentes": 0}
    assert [n["titulo"] for n in inf.no_casadas] == ["Sin TMDB", "Ranma"]
    async with db.fabrica()() as s:
        peli = (await s.execute(select(Obra).where(Obra.tipo == "pelicula"))).scalar_one()
        assert peli.tmdb_id == 120 and peli.vigilada is False and peli.titulo.startswith("El señor")
        assert peli.raiz == str(stack["plex"] / "Peliculas")
        f = (await s.execute(select(Fichero).where(Fichero.obra_id == peli.id))).scalar_one()
        assert f.calidad == "Bluray-1080p" and f.audio == ["es", "ja"] and f.subs == ["es", "en"]
        assert f.tamano == 1234 and f.inodo  # del disco, no de Radarr
        assert f.duracion_seg == 1440

        serie = (await s.execute(select(Obra).where(Obra.tipo == "serie"))).scalar_one()
        assert serie.tmdb_id == 220542 and serie.raiz == str(stack["plex"] / "Anime" / "Series")
        eps = {(t.numero, e.numero): e for e, t in (await s.execute(
            select(Episodio, Temporada).join(Temporada, Episodio.temporada_id == Temporada.id)
            .where(Episodio.obra_id == serie.id))).all()}
        temps = {t.numero: t for t in (await s.execute(
            select(Temporada).where(Temporada.obra_id == serie.id))).scalars()}
        assert temps[0].vigilada is False and temps[1].vigilada is True
        assert eps[(1, 1)].vigilado and not eps[(1, 2)].vigilado and not eps[(0, 1)].vigilado
        ficheros = {fi.ruta.rsplit("/", 1)[1]: fi for fi in (await s.execute(
            select(Fichero).where(Fichero.obra_id == serie.id))).scalars()}
        assert ficheros["S01E01.mkv"].episodio_id == eps[(1, 1)].id
        assert ficheros["S02E01.mkv"].episodio_id == eps[(1, 3)].id  # por mapa, no por el absoluto de Sonarr
        assert ficheros["S03E01.mkv"].episodio_id is None
    assert inf.ficheros["episodio_casado"] == 2 and inf.ficheros["episodio_sin_casar"] == 1
    assert inf.episodios_sin_casar[0]["sonarr"] == ["S04E01"]

    # Prowlarr: 2 Cardigann creados con sus límites; el Newznab no.
    async with db.fabrica()() as s:
        idx = {i.nombre: i for i in (await s.execute(select(Indexador))).scalars()}
    assert set(idx) == {"HD-Olimpo (API)", "PuntoTorrent"}
    hdo = idx["HD-Olimpo (API)"]
    assert hdo.tipo == "hdolimpo" and hdo.secreto_ref == "hdolimpo" and hdo.ajustes["seed_ratio"] == 2.0
    assert hdo.perfil_huella == "automatismo"
    assert (hdo.presupuestos[0].max_consultas, hdo.presupuestos[0].max_grabs) == (300, 10)
    assert idx["PuntoTorrent"].url_base == "https://xbt.puntotorrent.com/"
    sec_path = stack["tmp"] / "out" / "secretos.toml"
    sec = tomllib.loads(sec_path.read_text())
    assert sec == {"hdolimpo": {"token": "TOKEN-HDO"}, "puntotorrent": {"usuario": "javi", "password": 'p"ass'},
                   "cliente_transmission": {"usuario": "tu", "password": "tp"}}
    assert [c["resultado"] for c in inf.clientes] == ["creado", "no soportado"]
    async with db.fabrica()() as s:
        cli = (await s.execute(select(Cliente))).scalar_one()
    assert cli.tipo == "transmission" and cli.url == "http://torrent.lan:9091/transmission/rpc"
    assert cli.ajustes["categorias"] == {"pelicula": {"etiqueta": "radarr", "carpeta": "/downloads/radarr"}}
    assert cli.ajustes["mapeo_rutas"] == {"remota": "/downloads", "local": str(stack["plex"]) + "/downloads"}
    assert stat.S_IMODE(os.stat(sec_path).st_mode) == 0o600

    # Seerr: javucio → javi (admin), ana (usuario); 2 peticiones.
    async with db.fabrica()() as s:
        us = {u.usuario: u for u in (await s.execute(select(Usuario))).scalars()}
        assert us["javi"].rol == "admin" and us["ana"].rol == "usuario"
        pets = (await s.execute(select(Peticion).order_by(Peticion.id))).scalars().all()
        assert [(p.obra.tmdb_id, p.estado) for p in pets] == [(120, "disponible"), (220542, "pendiente")]
        assert pets[0].usuario_id == us["ana"].id and pets[0].aprobada_por == us["javi"].id
        assert pets[0].creada.year == 2026 and pets[0].creada.month == 11
        assert [t.numero for t in pets[1].temporadas] == [1]
    cred = (stack["tmp"] / "out" / "usuarios.txt").read_text().splitlines()
    assert sorted(l.split("\t")[0] for l in cred) == ["ana", "javi"]

    # Grabs sin importar: AAAA (película) y CCCC (S01E02) adoptados; BBBB ya importado, no.
    async with db.fabrica()() as s:
        ds = {d.hash: d for d in (await s.execute(select(Descarga))).scalars()}
    assert set(ds) == {"aaaa", "cccc"}
    assert ds["aaaa"].etiqueta == "radarr" and ds["aaaa"].carpeta == "/downloads/radarr"
    assert ds["aaaa"].cliente_id == cli.id
    assert ds["cccc"].episodio_id == eps[(1, 2)].id and ds["cccc"].estado == "descargando"

    # Segunda pasada: nada nuevo y sin volver a pedir fichas a TMDB.
    antes = len(cat.falso.llamadas)
    async with db.fabrica()() as s:
        inf2 = await Importador(s, cat, _opciones(stack)).ejecutar()
    assert inf2.peliculas["nuevas"] == 0 and inf2.series["nuevas"] == 0 and inf2.ficheros["nuevos"] == 0
    assert inf2.peticiones["nuevas"] == 0 and not inf2.descargas_adoptadas
    assert all(i["resultado"] in ("ya existía", "no soportado") for i in inf2.indexadores)
    assert inf2.secretos == []
    assert {u["resultado"] for u in inf2.usuarios} == {"ya existía"}
    assert all("/find/" in str(r.url) for r in cat.falso.llamadas[antes:])
    assert await _contar(Obra) == 2 and await _contar(Fichero) == 4 and await _contar(Peticion) == 2


async def test_fichero_ausente_se_informa(stack, cat):
    (stack["plex"] / "Anime/Series/Boticaria/Season 03/S03E01.mkv").unlink()
    async with db.fabrica()() as s:
        inf = await Importador(s, cat, _opciones(stack, seerr=None, prowlarr=None)).ejecutar()
    assert inf.ficheros["ausentes_en_disco"] == 1 and inf.ausentes[0].endswith("S03E01.mkv")
    assert await _contar(Fichero) == 3


def test_fusionar_secretos_respeta_lo_existente(tmp_path):
    p = tmp_path / "s.toml"
    p.write_text('# mío\n[tmdb]\ntoken = "x"\n\n[hdolimpo]\ntoken = "ya"\n')
    añadidas = fusionar_secretos(p, {"hdolimpo": {"token": "nuevo"}, "puntotorrent": {"usuario": "u"},
                                     "tmdb": {"otra": "y"}})
    assert añadidas == ["puntotorrent.usuario", "tmdb.otra"]
    d = tomllib.loads(p.read_text())
    assert d["hdolimpo"]["token"] == "ya" and d["tmdb"] == {"token": "x", "otra": "y"}
    assert p.read_text().startswith("# mío")


def test_utilidades():
    assert mapear("/data/Series/X", [("/data", "/volume1/plex")]) == "/volume1/plex/Series/X"
    assert mapear("/database/X", [("/data", "/volume1/plex")]) == "/database/X"
    assert tmdb_de_carpeta("/data/Peliculas/Up (2009) {tmdb-14160}") == 14160
    assert tmdb_de_carpeta("/data/Peliculas/Up (2009) [tmdbid-14160]") == 14160
    assert tmdb_de_carpeta("/data/Peliculas/Up (2009)") is None
    assert idiomas("spa/eng/und") == ["es", "en"] and idiomas(["jpn"]) == ["ja"]
    assert segundos("01:00:30.5") == 3630.5 and segundos("") is None
    assert calidad('{"quality": 20}', CALIDADES_SONARR) == "Remux-1080p"
    assert calidad('{"quality": 0}', CALIDADES_SONARR) is None


def test_grabs_respetan_ventana(stack):
    from datetime import datetime, timezone
    assert leer_grabs(stack["radarr"], "radarr", datetime(2100, 1, 1, tzinfo=timezone.utc)) == []


async def test_cli_simular(stack, cat, monkeypatch, capsys):
    from sparrow.catalogo import dependencias
    from sparrow.importar.__main__ import argumentos, principal

    monkeypatch.setattr(dependencias, "cliente_tmdb", lambda: cat.tmdb)
    a = argumentos(["--sonarr", str(stack["sonarr"]), "--radarr", str(stack["radarr"]),
                    "--prowlarr", str(stack["prowlarr"]), "--seerr", str(stack["seerr"]), "--simular",
                    "--ruta", f"/data={stack['plex']}", "--informe", str(stack["tmp"] / "inf.json")])
    assert await principal(a) == 0
    salida = capsys.readouterr().out
    assert "SIMULADA" in salida and "Películas: 2 leídas, 1 nuevas" in salida
    assert json.loads((stack["tmp"] / "inf.json").read_text())["simulado"] is True
    assert await _contar(Obra) == 0


def test_cli_exige_una_fuente():
    from sparrow.importar.__main__ import argumentos

    with pytest.raises(SystemExit):
        argumentos([])


def _grande(ruta):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with open(ruta, "wb") as fh:
        fh.truncate(60 * 1024**2)


async def test_escanear_peliculas_en_subcarpetas(tmp_path, cat):
    pelis = tmp_path / "Peliculas"
    _grande(pelis / "Disney" / "The Lord of the Rings The Fellowship of the Ring (2001)" / "esdla.1080p.BluRay.mkv")
    _grande(pelis / "Disney" / "Desconocida (1990)" / "a.mkv")
    _grande(pelis / "Recopilaciones" / "Sin anio" / "b.mkv")
    op = Opciones(escanear_peliculas=[str(pelis)])
    async with db.fabrica()() as s:
        inf = await Importador(s, cat, op).ejecutar()
    assert inf.disco == {"vistos": 3, "reconocidos": 1, "no_reconocidos": 2}
    async with db.fabrica()() as s:
        obra = (await s.execute(select(Obra))).scalar_one()
        assert obra.tmdb_id == 120 and obra.raiz == str(pelis / "Disney") and obra.vigilada is False
        f = (await s.execute(select(Fichero))).scalar_one()
        assert f.ruta.endswith("esdla.1080p.BluRay.mkv") and f.calidad == "Bluray-1080p"
    assert "VÍDEOS EN DISCO SIN PELÍCULA TMDB (2)" in resumen(inf)
    async with db.fabrica()() as s:  # idempotente
        inf2 = await Importador(s, cat, op).ejecutar()
    assert inf2.disco["reconocidos"] == 0 and await _contar(Fichero) == 1


class TMDBCortos(TMDB):
    """Serie de cortos: TVDB numera por año de emisión, TMDB de otra forma."""

    def __call__(self, request):
        ruta = request.url.path.removeprefix("/3")
        if ruta == "/find/72497":
            return httpx.Response(200, json={"movie_results": [], "tv_results": [{"id": 1000, "name": "x"}]})
        if ruta == "/tv/1000/season/0":
            self.llamadas.append(request)
            return httpx.Response(200, json={"season_number": 0, "episodes": []})
        if ruta == "/tv/1000/season/1":
            self.llamadas.append(request)
            fechas = ["1940-07-27", "1941-03-01", "1941-03-01", "1942-05-05"]
            return httpx.Response(200, json={"season_number": 1, "episodes": [
                {"season_number": 1, "episode_number": i + 1, "name": f"C{i + 1}", "air_date": d}
                for i, d in enumerate(fechas)]})
        return super().__call__(request)


async def test_episodios_por_fecha_de_emision(tmp_path):
    plex = tmp_path / "plex"
    for n in ("a", "b", "c", "d"):
        _video(plex, f"Series/Cortos/{n}.mkv")
    sonarr = tmp_path / "sonarr.db"
    _sqlite(sonarr, """
        CREATE TABLE Series (Id INTEGER PRIMARY KEY, TvdbId INTEGER, TmdbId INTEGER, ImdbId TEXT, Title TEXT,
                             Year INTEGER, Path TEXT, Monitored INTEGER, SeriesType INTEGER, Seasons TEXT);
        CREATE TABLE Episodes (Id INTEGER PRIMARY KEY, SeriesId INTEGER, SeasonNumber INTEGER, EpisodeNumber INTEGER,
                               AbsoluteEpisodeNumber INTEGER, Monitored INTEGER, EpisodeFileId INTEGER, AirDate TEXT);
        CREATE TABLE EpisodeFiles (Id INTEGER PRIMARY KEY, SeriesId INTEGER, SeasonNumber INTEGER,
                                   RelativePath TEXT, Size INTEGER, Quality TEXT, MediaInfo TEXT);
    """, [
        ("INSERT INTO Series VALUES (?,?,?,?,?,?,?,?,?,?)",
         [(1, 72497, 0, None, "Cortos", 1940, "/data/Series/Cortos", 1, 0, "[]")]),
        ("INSERT INTO Episodes VALUES (?,?,?,?,?,?,?,?)", [
            (1, 1, 1940, 1, None, 1, 1, "1940-07-27"),
            (2, 1, 1941, 1, None, 1, 2, "1941-03-01"),  # dos cortos el mismo día: por orden
            (3, 1, 1941, 2, None, 1, 3, "1941-03-01"),
            (4, 1, 1, 1, None, 1, 4, "1942-05-05"),     # S01E01 existe en TMDB pero la fecha no cuadra
        ]),
        ("INSERT INTO EpisodeFiles VALUES (?,?,?,?,?,?,?)",
         [(i, 1, 0, f"{n}.mkv", 1, None, None) for i, n in enumerate("abcd", 1)]),
    ])
    falso = TMDBCortos()
    c = Catalogo(ClienteTMDB("tok", cliente=httpx.AsyncClient(base_url=URL_BASE, transport=httpx.MockTransport(falso)),
                             por_segundo=1000), AliasEnMemoria())
    async with db.fabrica()() as s:
        inf = await Importador(s, c, Opciones(sonarr=sonarr, rutas=[("/data", str(plex))], dias_grabs=0)).ejecutar()
    assert inf.ficheros["episodio_casado"] == 4, (inf.no_casadas, inf.ficheros, inf.ausentes)
    async with db.fabrica()() as s:
        filas = (await s.execute(select(Fichero.ruta, Episodio.numero).join(Episodio, Fichero.episodio_id == Episodio.id)
                                 )).all()
    assert {r.rsplit("/", 1)[1]: n for r, n in filas} == {"a.mkv": 1, "b.mkv": 2, "c.mkv": 3, "d.mkv": 4}


async def test_reimportar_casa_los_que_quedaron_sin_episodio(stack, cat):
    async with db.fabrica()() as s:
        await Importador(s, cat, _opciones(stack, seerr=None, prowlarr=None)).ejecutar()
        await s.execute(Fichero.__table__.update().values(episodio_id=None))
        await s.commit()
    async with db.fabrica()() as s:
        inf = await Importador(s, cat, _opciones(stack, seerr=None, prowlarr=None)).ejecutar()
    assert inf.ficheros["episodio_casado"] == 2 and inf.ficheros["recasados"] == 2
    async with db.fabrica()() as s:
        n = (await s.execute(select(func.count()).select_from(Fichero).where(Fichero.episodio_id.is_not(None))
                             )).scalar_one()
    assert n == 2


async def test_escanear_suelta_en_coleccion_y_sin_anio(tmp_path, cat):
    pelis = tmp_path / "Peliculas"
    _grande(pelis / "Sagas" / "El señor de los anillos La comunidad del anillo (2001) 1080p.mkv")
    _grande(pelis / "Disney" / "Ignota" / "x.mkv")
    async with db.fabrica()() as s:
        inf = await Importador(s, cat, Opciones(escanear_peliculas=[str(pelis)])).ejecutar()
    assert inf.disco["reconocidos"] == 1 and inf.no_reconocidos[0].endswith("Ignota/x.mkv")
    async with db.fabrica()() as s:
        obra = (await s.execute(select(Obra))).scalar_one()
    assert obra.tmdb_id == 120 and obra.raiz == str(pelis / "Sagas")


async def test_peticion_aprobada_ya_en_biblioteca_queda_disponible(stack, cat):
    """Seerr deja «aprobada» lo ya descargado: no debe salir como pedido en Sparrow."""
    con = sqlite3.connect(stack["seerr"])
    con.execute("UPDATE media_request SET status = 2 WHERE id = 2")  # aprobada, media «procesando»
    con.commit()
    con.close()
    # Sin Sonarr todavía no hay ficheros de la serie: sigue aprobada.
    async with db.fabrica()() as s:
        await Importador(s, cat, _opciones(stack, sonarr=None, prowlarr=None)).ejecutar()
    async with db.fabrica()() as s:
        estados = {p.obra.tmdb_id: p.estado for p in (await s.execute(select(Peticion))).scalars()}
    assert estados == {120: "disponible", 220542: "aprobada"}
    # Reproceso con Sonarr: la serie tiene ficheros, la importada se corrige.
    async with db.fabrica()() as s:
        inf = await Importador(s, cat, _opciones(stack, prowlarr=None)).ejecutar()
    assert inf.peticiones["corregidas"] == 1
    async with db.fabrica()() as s:
        estados = {p.obra.tmdb_id: p.estado for p in (await s.execute(select(Peticion))).scalars()}
    assert estados == {120: "disponible", 220542: "disponible"}
