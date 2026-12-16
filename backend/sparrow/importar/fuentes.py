"""Lectura en solo lectura de las BBDD SQLite del stack actual.

Sonarr 4, Radarr 5+ (tabla MovieMetadata), Prowlarr 1+ y Seerr (TypeORM).
Nombres de tablas y columnas verificados contra el código fuente de cada
proyecto (TableMapping.cs y entidades), 16-12-2026. Solo SELECT: el fichero se
abre con `mode=ro` y, si el volumen es de solo lectura y la BBDD está en modo
WAL, con `immutable=1` (no ve lo que haya en el -wal sin volcar: parar la app antes).
"""
from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

# Qualities/Quality.cs de cada proyecto: id -> nombre (mismo formato que calidad_de()).
CALIDADES_SONARR = {
    0: "Unknown", 1: "SDTV", 2: "DVD", 3: "WEBDL-1080p", 4: "HDTV-720p", 5: "WEBDL-720p", 6: "Bluray-720p",
    7: "Bluray-1080p", 8: "WEBDL-480p", 9: "HDTV-1080p", 10: "Raw-HD", 12: "WEBRip-480p", 13: "Bluray-480p",
    14: "WEBRip-720p", 15: "WEBRip-1080p", 16: "HDTV-2160p", 17: "WEBRip-2160p", 18: "WEBDL-2160p",
    19: "Bluray-2160p", 20: "Remux-1080p", 21: "Remux-2160p", 22: "Bluray-576p",
}
CALIDADES_RADARR = {
    0: "Unknown", 1: "SDTV", 2: "DVD", 3: "WEBDL-1080p", 4: "HDTV-720p", 5: "WEBDL-720p", 6: "Bluray-720p",
    7: "Bluray-1080p", 8: "WEBDL-480p", 9: "HDTV-1080p", 10: "Raw-HD", 12: "WEBRip-480p", 14: "WEBRip-720p",
    15: "WEBRip-1080p", 16: "HDTV-2160p", 17: "WEBRip-2160p", 18: "WEBDL-2160p", 19: "Bluray-2160p",
    20: "Bluray-480p", 21: "Bluray-576p", 22: "BR-DISK", 23: "DVD-R", 24: "WORKPRINT", 25: "CAM",
    26: "TELESYNC", 27: "TELECINE", 28: "DVDSCR", 29: "REGIONAL", 30: "Remux-1080p", 31: "Remux-2160p",
}
_ISO = {"spa": "es", "esp": "es", "eng": "en", "cat": "ca", "jpn": "ja", "fre": "fr", "fra": "fr", "ger": "de",
        "deu": "de", "ita": "it", "por": "pt", "glg": "gl", "baq": "eu", "eus": "eu", "kor": "ko", "chi": "zh",
        "zho": "zh"}


class ErrorFuente(Exception):
    pass


def abrir(ruta: str | Path) -> sqlite3.Connection:
    p = Path(ruta)
    if not p.is_file():
        raise ErrorFuente(f"no existe {p}")
    for extra in ("mode=ro", "mode=ro&immutable=1"):
        try:
            c = sqlite3.connect(f"file:{p.resolve()}?{extra}", uri=True)
            c.row_factory = sqlite3.Row
            c.execute("SELECT count(*) FROM sqlite_master").fetchone()
            if "immutable" in extra:
                log.warning("%s abierto con immutable=1: lo que quede en el -wal no se ve", p.name)
            return c
        except sqlite3.OperationalError as e:
            ultimo = e
    raise ErrorFuente(f"no se puede abrir {p}: {ultimo}")


def _columnas(c: sqlite3.Connection, tabla: str) -> set[str]:
    return {r["name"] for r in c.execute(f'PRAGMA table_info("{tabla}")')}


def _json(valor, defecto=None):
    if valor in (None, ""):
        return defecto
    if isinstance(valor, (dict, list)):
        return valor
    try:
        return json.loads(valor)
    except (TypeError, ValueError):
        return defecto


def _fecha(valor) -> datetime | None:
    if not valor:
        return None
    try:
        d = datetime.fromisoformat(str(valor).replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _dia(valor) -> date | None:
    try:
        return date.fromisoformat(str(valor)[:10]) if valor else None
    except ValueError:
        return None


def idiomas(valor) -> list[str]:
    """MediaInfo de Sonarr/Radarr: lista o «spa/eng» → ['es', 'en'] sin repetir."""
    if not valor:
        return []
    partes = valor if isinstance(valor, list) else str(valor).replace(",", "/").split("/")
    fuera: list[str] = []
    for x in partes:
        x = str(x).strip().lower()
        if not x or x == "und":
            continue
        iso = _ISO.get(x, x[:2])
        if iso not in fuera:
            fuera.append(iso)
    return fuera


def segundos(duracion) -> float | None:
    """'01:23:45.120' → 5025.12."""
    if not duracion:
        return None
    try:
        h, m, s = str(duracion).split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)
    except ValueError:
        return None


def calidad(valor, tabla: dict[int, str]) -> str | None:
    q = _json(valor, {}) or {}
    qid = q.get("quality")
    if isinstance(qid, dict):
        qid = qid.get("id")
    nombre = tabla.get(qid) if isinstance(qid, int) else None
    return None if nombre in (None, "Unknown") else nombre


# ---------------- Sonarr ----------------
@dataclass
class FicheroArr:
    id: int
    ruta: str  # tal como la ve Sonarr/Radarr (/data/...)
    tamano: int | None
    calidad: str | None
    audio: list[str] = field(default_factory=list)
    subs: list[str] = field(default_factory=list)
    duracion_seg: float | None = None


@dataclass
class EpisodioArr:
    temporada: int
    numero: int
    absoluto: int | None
    vigilado: bool
    fichero_id: int | None
    fecha: date | None = None  # AirDate (fecha de emisión según TVDB)


@dataclass
class SerieArr:
    id: int
    titulo: str
    anio: int | None
    ruta: str
    vigilada: bool
    tvdb_id: int | None
    tmdb_id: int | None
    imdb_id: str | None
    tipo_serie: int  # 0 standard, 1 daily, 2 anime
    temporadas: dict[int, bool] = field(default_factory=dict)  # numero -> vigilada
    episodios: list[EpisodioArr] = field(default_factory=list)
    ficheros: dict[int, FicheroArr] = field(default_factory=dict)


@dataclass
class PeliculaArr:
    id: int
    titulo: str
    anio: int | None
    ruta: str
    vigilada: bool
    tmdb_id: int | None
    imdb_id: str | None
    fichero: FicheroArr | None = None


@dataclass
class GrabArr:
    """Grab del historial sin importación posterior (posible torrent en curso)."""

    hash: str
    titulo: str
    fecha: datetime | None
    serie_id: int | None = None
    pelicula_id: int | None = None
    temporada: int | None = None
    episodio: int | None = None


def _fichero(r: sqlite3.Row, base: str, tabla_calidad: dict[int, str]) -> FicheroArr:
    mi = _json(r["MediaInfo"], {}) or {}
    return FicheroArr(
        id=r["Id"], ruta=str(Path(base) / r["RelativePath"]), tamano=r["Size"],
        calidad=calidad(r["Quality"], tabla_calidad),
        audio=idiomas(mi.get("audioLanguages")), subs=idiomas(mi.get("subtitles")),
        duracion_seg=segundos(mi.get("runTime")),
    )


def leer_sonarr(ruta: str | Path) -> list[SerieArr]:
    c = abrir(ruta)
    try:
        cols = _columnas(c, "Series")
        tmdb = "TmdbId" if "TmdbId" in cols else "0 AS TmdbId"
        series: dict[int, SerieArr] = {}
        for r in c.execute(
            f"SELECT Id, Title, Year, Path, Monitored, TvdbId, {tmdb}, ImdbId, SeriesType, Seasons FROM Series"
        ):
            temporadas = {int(t["seasonNumber"]): bool(t.get("monitored", True))
                          for t in (_json(r["Seasons"], []) or []) if "seasonNumber" in t}
            series[r["Id"]] = SerieArr(
                id=r["Id"], titulo=r["Title"], anio=r["Year"] or None, ruta=r["Path"], vigilada=bool(r["Monitored"]),
                tvdb_id=r["TvdbId"] or None, tmdb_id=r["TmdbId"] or None, imdb_id=r["ImdbId"] or None,
                tipo_serie=r["SeriesType"] or 0, temporadas=temporadas,
            )
        for r in c.execute("SELECT * FROM EpisodeFiles"):
            s = series.get(r["SeriesId"])
            if s:
                s.ficheros[r["Id"]] = _fichero(r, s.ruta, CALIDADES_SONARR)
        fecha = "AirDate" if "AirDate" in _columnas(c, "Episodes") else "NULL AS AirDate"
        for r in c.execute(
            "SELECT SeriesId, SeasonNumber, EpisodeNumber, AbsoluteEpisodeNumber, Monitored, EpisodeFileId, "
            f"{fecha} FROM Episodes ORDER BY SeriesId, SeasonNumber, EpisodeNumber"
        ):
            s = series.get(r["SeriesId"])
            if s:
                s.episodios.append(EpisodioArr(r["SeasonNumber"], r["EpisodeNumber"], r["AbsoluteEpisodeNumber"],
                                               bool(r["Monitored"]), r["EpisodeFileId"] or None,
                                               _dia(r["AirDate"])))
        return list(series.values())
    finally:
        c.close()


def leer_radarr(ruta: str | Path) -> list[PeliculaArr]:
    c = abrir(ruta)
    try:
        ficheros = {r["Id"]: r for r in c.execute("SELECT * FROM MovieFiles")}
        pelis = []
        for r in c.execute(
            "SELECT m.Id, m.Path, m.Monitored, m.MovieFileId, mm.Title, mm.Year, mm.TmdbId, mm.ImdbId "
            "FROM Movies m JOIN MovieMetadata mm ON mm.Id = m.MovieMetadataId"
        ):
            p = PeliculaArr(id=r["Id"], titulo=r["Title"], anio=r["Year"] or None, ruta=r["Path"],
                            vigilada=bool(r["Monitored"]), tmdb_id=r["TmdbId"] or None, imdb_id=r["ImdbId"] or None)
            f = ficheros.get(r["MovieFileId"])
            if f is not None:
                p.fichero = _fichero(f, p.ruta, CALIDADES_RADARR)
            pelis.append(p)
        return pelis
    finally:
        c.close()


def leer_grabs(ruta: str | Path, tipo: str, desde: datetime) -> list[GrabArr]:
    """Grabs (EventType 1) sin ningún evento posterior con el mismo DownloadId
    (importado, fallido, ignorado...). tipo: 'sonarr' | 'radarr'."""
    c = abrir(ruta)
    try:
        if tipo == "sonarr":
            q = ("SELECT h.DownloadId, h.SourceTitle, h.Date, h.EventType, h.SeriesId, e.SeasonNumber, e.EpisodeNumber "
                 "FROM History h LEFT JOIN Episodes e ON e.Id = h.EpisodeId "
                 "WHERE h.DownloadId IS NOT NULL AND h.DownloadId != '' ORDER BY h.Date")
        else:
            q = ("SELECT DownloadId, SourceTitle, Date, EventType, MovieId FROM History "
                 "WHERE DownloadId IS NOT NULL AND DownloadId != '' ORDER BY Date")
        grabs: dict[str, GrabArr] = {}
        cerrados: set[str] = set()
        for r in c.execute(q):
            h = r["DownloadId"].lower()
            if r["EventType"] != 1:
                cerrados.add(h)
                continue
            if h in grabs:
                continue
            g = GrabArr(hash=h, titulo=r["SourceTitle"], fecha=_fecha(r["Date"]))
            if tipo == "sonarr":
                g.serie_id, g.temporada, g.episodio = r["SeriesId"], r["SeasonNumber"], r["EpisodeNumber"]
            else:
                g.pelicula_id = r["MovieId"]
            grabs[h] = g
        return [g for h, g in grabs.items() if h not in cerrados and (g.fecha is None or g.fecha >= desde)]
    finally:
        c.close()


# ---------------- clientes de descarga (Sonarr/Radarr) ----------------
@dataclass
class ClienteArr:
    nombre: str
    implementacion: str  # 'Transmission' | 'QBittorrent' | ...
    activo: bool
    prioridad: int
    url: str
    usuario: str | None
    password: str | None
    categoria: str | None  # tvCategory / movieCategory
    carpeta: str | None  # tvDirectory / movieDirectory (solo Transmission)
    origen: str  # 'sonarr' | 'radarr'


@dataclass
class MapeoArr:
    host: str
    remota: str
    local: str


def leer_clientes(ruta: str | Path, tipo: str) -> tuple[list[ClienteArr], list[MapeoArr]]:
    """DownloadClients y RemotePathMappings de Sonarr/Radarr. tipo: 'sonarr' | 'radarr'."""
    c = abrir(ruta)
    pre = "tv" if tipo == "sonarr" else "movie"
    try:
        tablas = {x[0] for x in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        clientes = []
        filas = c.execute("SELECT Name, Implementation, Settings, Enable, Priority FROM DownloadClients ORDER BY Id") \
            if "DownloadClients" in tablas else []
        for r in filas:
            st = _json(r["Settings"], {}) or {}
            esquema = "https" if st.get("useSsl") else "http"
            base = (st.get("urlBase") or "").strip("/")
            url = f"{esquema}://{st.get('host', 'localhost')}:{st.get('port', '')}"
            if r["Implementation"] == "Transmission":
                url += f"/{base or 'transmission'}/rpc"
            elif base:
                url += f"/{base}"
            clientes.append(ClienteArr(
                nombre=r["Name"], implementacion=r["Implementation"], activo=bool(r["Enable"]),
                prioridad=r["Priority"] or 1, url=url, usuario=st.get("username") or None,
                password=st.get("password") or None, categoria=st.get(f"{pre}Category") or None,
                carpeta=st.get(f"{pre}Directory") or None, origen=tipo,
            ))
        mapeos = []
        if "RemotePathMappings" in tablas:
            for r in c.execute("SELECT Host, RemotePath, LocalPath FROM RemotePathMappings"):
                mapeos.append(MapeoArr(r["Host"], r["RemotePath"].rstrip("/"), r["LocalPath"].rstrip("/")))
        return clientes, mapeos
    finally:
        c.close()


# ---------------- Prowlarr ----------------
@dataclass
class IndexadorProwlarr:
    id: int
    nombre: str
    implementacion: str
    definicion: str | None
    url_base: str | None
    activo: bool
    prioridad: int
    campos: dict  # ExtraFieldData (incluye credenciales)
    max_consultas: int | None
    max_grabs: int | None
    ventana_segundos: int
    seed_ratio: float | None
    seed_tiempo_min: int | None


def leer_prowlarr(ruta: str | Path) -> list[IndexadorProwlarr]:
    c = abrir(ruta)
    try:
        fuera = []
        for r in c.execute("SELECT Id, Name, Implementation, Settings, Enable, Priority FROM Indexers ORDER BY Id"):
            st = _json(r["Settings"], {}) or {}
            base = st.get("baseSettings") or {}
            torr = st.get("torrentBaseSettings") or {}
            fuera.append(IndexadorProwlarr(
                id=r["Id"], nombre=r["Name"], implementacion=r["Implementation"],
                definicion=st.get("definitionFile"), url_base=st.get("baseUrl"), activo=bool(r["Enable"]),
                prioridad=r["Priority"] if r["Priority"] is not None else 25,
                campos=dict(st.get("extraFieldData") or {}),
                max_consultas=base.get("queryLimit"), max_grabs=base.get("grabLimit"),
                ventana_segundos=3600 if base.get("limitsUnit") == 1 else 86400,
                seed_ratio=torr.get("seedRatio"), seed_tiempo_min=torr.get("seedTime"),
            ))
        return fuera
    finally:
        c.close()


# ---------------- Seerr ----------------
@dataclass
class UsuarioSeerr:
    id: int
    nombre: str
    admin: bool


@dataclass
class PeticionSeerr:
    id: int
    tipo: str  # 'movie' | 'tv'
    tmdb_id: int
    estado: int  # MediaRequestStatus 1..5
    estado_media: int  # MediaStatus 1..7
    usuario_id: int | None
    modificada_por: int | None
    creada: datetime | None
    actualizada: datetime | None
    temporadas: list[int] = field(default_factory=list)


def nombre_usuario(username: str | None, plex: str | None, jellyfin: str | None, email: str | None) -> str:
    for v in (username, plex, jellyfin, (email or "").split("@")[0]):
        if v and v.strip():
            limpio = "".join(ch for ch in v.strip().lower() if ch.isalnum() or ch in "._-")
            if limpio:
                return limpio[:64]
    return ""


def leer_seerr(ruta: str | Path) -> tuple[list[UsuarioSeerr], list[PeticionSeerr]]:
    c = abrir(ruta)
    try:
        usuarios = []
        for r in c.execute('SELECT id, email, username, plexUsername, jellyfinUsername, permissions FROM "user"'):
            nombre = nombre_usuario(r["username"], r["plexUsername"], r["jellyfinUsername"], r["email"])
            usuarios.append(UsuarioSeerr(r["id"], nombre or f"usuario{r['id']}",
                                         admin=r["id"] == 1 or bool((r["permissions"] or 0) & 2)))
        cols = _columnas(c, "media_request")
        filtro = "WHERE COALESCE(r.is4k, 0) = 0" if "is4k" in cols else ""
        peticiones: dict[int, PeticionSeerr] = {}
        for r in c.execute(
            "SELECT r.id, r.type, r.status, r.requestedById, r.modifiedById, r.createdAt, r.updatedAt, "
            f"m.tmdbId, m.status AS media_status FROM media_request r JOIN media m ON m.id = r.mediaId {filtro} "
            "ORDER BY r.id"
        ):
            peticiones[r["id"]] = PeticionSeerr(
                id=r["id"], tipo=r["type"], tmdb_id=r["tmdbId"], estado=r["status"], estado_media=r["media_status"],
                usuario_id=r["requestedById"], modificada_por=r["modifiedById"],
                creada=_fecha(r["createdAt"]), actualizada=_fecha(r["updatedAt"]),
            )
        for r in c.execute('SELECT requestId, seasonNumber FROM season_request ORDER BY seasonNumber'):
            p = peticiones.get(r["requestId"])
            if p and r["seasonNumber"] not in p.temporadas:
                p.temporadas.append(r["seasonNumber"])
        return usuarios, list(peticiones.values())
    finally:
        c.close()
