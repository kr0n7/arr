"""Migración del stack actual (Sonarr, Radarr, Prowlarr, Seerr) a la BBDD de Sparrow.

Idempotente: cada cosa se busca por su clave natural antes de crearla
(obra por tmdb_id+tipo, fichero por ruta, indexador por nombre, usuario por
nombre, petición por obra+usuario, descarga por hash). Repetirlo no duplica ni
pisa lo que ya se haya cambiado en Sparrow: la vigilancia de Sonarr/Radarr solo
se aplica a las obras que crea esta ejecución.

Con `simular` todo se hace dentro de una transacción que se deshace al final
(el informe es el real) y no se escribe ningún fichero.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets as _secrets
import tomllib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow import ajustes_app, eventos
from sparrow.auth import seguridad as seg
from sparrow.catalogo.normalizar import normalizar, similitud
from sparrow.catalogo.numeracion import MapaTemporadas
from sparrow.catalogo.parser import parsear_release
from sparrow.catalogo.servicio import Catalogo
from sparrow.catalogo.tmdb import ErrorTMDB
from sparrow.catalogo.trabajos import sincronizar_obra
from sparrow.descargas.importacion import dentro_de, ficheros_video
from sparrow.descargas.trabajos import calidad_de
from sparrow.indexadores.gobernador import PRESUPUESTO_DEFECTO
from sparrow.models.peticiones import ESTADOS_ACTIVOS
from sparrow.descargas import clientes as clientes_desc
from sparrow.descargas.cliente import ErrorCliente
from sparrow.models import (
    Cliente, Descarga, Episodio, Fichero, Indexador, Obra, Peticion, PeticionTemporada, Presupuesto, Temporada, Usuario,
)

from . import fuentes as f

log = logging.getLogger(__name__)

RE_TMDB_CARPETA = re.compile(r"(?i)[\[{]tmdb(?:id)?-(\d+)[\]}]")

# definitionFile de Prowlarr -> (tipo Sparrow, sección de secretos, {clave secreto: campo Prowlarr}, url por defecto)
DEFINICIONES = {
    "hdolimpo-api": ("hdolimpo", "hdolimpo", {"token": "apikey"}, "https://hd-olimpo.club/"),
    "puntotorrent": ("puntotorrent", "puntotorrent", {"usuario": "username", "password": "password"},
                     "https://xbt.puntotorrent.com/"),
}

# MediaRequestStatus de Seerr -> estado de petición
ESTADOS_SEERR = {1: "pendiente", 2: "aprobada", 3: "rechazada", 4: "fallida", 5: "disponible"}
MEDIA_EN_BIBLIOTECA = (4, 5)  # MediaStatus de Seerr: parcialmente disponible, disponible


@dataclass
class Opciones:
    sonarr: Path | None = None
    radarr: Path | None = None
    prowlarr: Path | None = None
    seerr: Path | None = None
    simular: bool = False
    # Mapeo de rutas de Sonarr/Radarr -> rutas de este contenedor (p. ej. [("/data", "/media")]).
    rutas: list[tuple[str, str]] = field(default_factory=list)
    comprobar_disco: bool = True
    secretos_salida: Path | None = None
    credenciales_salida: Path | None = None
    mapa_usuarios: dict[str, str] = field(default_factory=dict)
    dias_grabs: int = 30
    # Raíces de películas que se recorren en disco (subcarpetas incluidas, p. ej. Peliculas/Disney)
    # para registrar las que Radarr no conoce. Vacío = no se escanea.
    escanear_peliculas: list[str] = field(default_factory=list)
    # Vuelve a pedir la ficha a TMDB de las series ya importadas (recalcula el mapa de temporadas).
    refrescar_tmdb: bool = False


@dataclass
class Informe:
    simulado: bool = False
    peliculas: dict = field(default_factory=lambda: {"leidas": 0, "nuevas": 0, "existentes": 0})
    disco: dict = field(default_factory=lambda: {"vistos": 0, "reconocidos": 0, "no_reconocidos": 0})
    no_reconocidos: list[str] = field(default_factory=list)  # vídeos en disco sin película TMDB clara
    reconocidos_sin_anio: list[str] = field(default_factory=list)  # casados solo por título exacto: revisar
    series: dict = field(default_factory=lambda: {"leidas": 0, "nuevas": 0, "existentes": 0, "fusionadas": 0})
    ficheros: dict = field(default_factory=lambda: {
        "nuevos": 0, "existentes": 0, "ausentes_en_disco": 0, "episodio_casado": 0, "episodio_sin_casar": 0,
        "multiepisodio": 0, "recasados": 0})
    no_casadas: list[dict] = field(default_factory=list)  # obras sin TMDB
    episodios_sin_casar: list[dict] = field(default_factory=list)
    ausentes: list[str] = field(default_factory=list)
    indexadores: list[dict] = field(default_factory=list)
    clientes: list[dict] = field(default_factory=list)
    secretos: list[str] = field(default_factory=list)  # claves escritas, nunca valores
    usuarios: list[dict] = field(default_factory=list)
    peticiones: dict = field(default_factory=lambda: {"leidas": 0, "nuevas": 0, "existentes": 0, "sin_obra": 0, "corregidas": 0})
    descargas_adoptadas: list[dict] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    def dict(self) -> dict:
        return asdict(self)


def mapear(ruta: str, rutas: list[tuple[str, str]]) -> str:
    """Ruta de Sonarr/Radarr (p. ej. /data/...) -> ruta de este contenedor (p. ej. /media/...)."""
    for remota, local in rutas:
        remota = remota.rstrip("/")
        if ruta == remota or ruta.startswith(remota + "/"):
            return local.rstrip("/") + ruta[len(remota):]
    return ruta


def tmdb_de_carpeta(ruta: str) -> int | None:
    m = RE_TMDB_CARPETA.search(PurePosixPath(ruta).name)
    return int(m.group(1)) if m else None


class Importador:
    def __init__(self, s: AsyncSession, cat: Catalogo, op: Opciones):
        self.s, self.cat, self.op = s, cat, op
        self.inf = Informe(simulado=op.simular)
        self._secretos: dict[str, dict[str, str]] = {}
        self._credenciales: list[tuple[str, str]] = []
        self._obra_serie: dict[int, tuple[int, dict[tuple[int, int], int]]] = {}  # sonarr id -> (obra, (S,E)->ep)
        self._obra_peli: dict[int, int] = {}  # radarr id -> obra
        self._usuarios: dict[int, int] = {}  # seerr id -> acceso.usuario.id
        self._refrescadas: set[int] = set()
        self._raices: list[str] = []

    # ---------------- orquestación ----------------
    async def ejecutar(self) -> Informe:
        op = self.op
        self._raices = [r for r in (await ajustes_app.leer(self.s, "importacion.raices") or {}).values() if r]
        for origen, ruta in (("sonarr", op.sonarr), ("radarr", op.radarr)):
            if ruta:
                await self.clientes(*f.leer_clientes(ruta, origen))
        if op.radarr:
            await self.peliculas(f.leer_radarr(op.radarr))
        if op.sonarr:
            await self.series(f.leer_sonarr(op.sonarr))
        for raiz in op.escanear_peliculas:
            raiz = raiz or (await ajustes_app.leer(self.s, "importacion.raices") or {}).get("pelicula")
            if raiz:
                await self.escanear(raiz)
        desde = datetime.now(timezone.utc) - timedelta(days=op.dias_grabs)
        if op.radarr and op.dias_grabs > 0:
            await self.adoptar(f.leer_grabs(op.radarr, "radarr", desde))
        if op.sonarr and op.dias_grabs > 0:
            await self.adoptar(f.leer_grabs(op.sonarr, "sonarr", desde))
        if op.prowlarr:
            await self.indexadores(f.leer_prowlarr(op.prowlarr))
        if op.seerr:
            usuarios, peticiones = f.leer_seerr(op.seerr)
            await self.usuarios(usuarios)
            await self.peticiones(peticiones)
        eventos.registrar(self.s, "importacion", "Importación desde Sonarr/Radarr/Prowlarr/Seerr",
                          peliculas=self.inf.peliculas, series=self.inf.series, ficheros=self.inf.ficheros)
        if op.simular:
            await self.s.rollback()
        else:
            await self.s.commit()
            self._escribir_secretos()
            self._escribir_credenciales()
        return self.inf

    # ---------------- obras ----------------
    async def _obra(self, tipo: str, tmdb_id: int, vigilada: bool = True,
                    refrescar: bool = False) -> tuple[Obra, bool]:
        fila = (await self.s.execute(
            select(Obra).where(Obra.tmdb_id == tmdb_id, Obra.tipo == tipo))).scalar_one_or_none()
        nueva = fila is None
        if nueva:
            fila = Obra(tmdb_id=tmdb_id, tipo=tipo, titulo="", vigilada=vigilada)
            self.s.add(fila)
            await self.s.flush()
        if nueva or fila.actualizado_tmdb is None or (refrescar and tmdb_id not in self._refrescadas):
            self._refrescadas.add(tmdb_id)
            await sincronizar_obra(self.s, self.cat, fila)
            await self.s.flush()
        return fila, nueva

    def _raiz(self, fila: Obra, ruta_obra: str) -> None:
        # Carpeta padre de la obra: Peliculas, o una subcarpeta como Peliculas/Disney.
        raiz = str(PurePosixPath(mapear(ruta_obra, self.op.rutas)).parent)
        if fila.raiz is None:
            fila.raiz = raiz
        if self._raices and not any(dentro_de(raiz, r) for r in self._raices):
            self.inf.avisos.append(f"{fila.titulo}: raíz no esperada {raiz}")

    def _no_casada(self, origen: str, titulo: str, ruta: str, motivo: str, **extra) -> None:
        self.inf.no_casadas.append({"origen": origen, "titulo": titulo, "ruta": ruta, "motivo": motivo, **extra})

    async def peliculas(self, pelis: list[f.PeliculaArr]) -> None:
        for p in pelis:
            self.inf.peliculas["leidas"] += 1
            tmdb = tmdb_de_carpeta(p.ruta) or p.tmdb_id
            if not tmdb:
                self._no_casada("radarr", p.titulo, p.ruta, "sin tmdb_id")
                continue
            if p.tmdb_id and tmdb != p.tmdb_id:
                self.inf.avisos.append(f"{p.titulo}: la carpeta dice tmdb-{tmdb} y Radarr {p.tmdb_id}; manda la carpeta")
            try:
                async with self.s.begin_nested():
                    fila, nueva = await self._obra("pelicula", tmdb, p.vigilada)
                    self._raiz(fila, p.ruta)
                    if p.fichero:
                        await self._fichero(fila, None, p.fichero)
            except (ErrorTMDB, httpx.HTTPError) as e:
                self._no_casada("radarr", p.titulo, p.ruta, str(e), tmdb_id=tmdb)
                continue
            self.inf.peliculas["nuevas" if nueva else "existentes"] += 1
            self._obra_peli[p.id] = fila.id

    # ---------------- películas en disco ----------------
    async def escanear(self, raiz: str) -> None:
        """Vídeos bajo `raiz` (a cualquier profundidad) que no están registrados. TMDB por
        {tmdb-N} en la carpeta o el nombre; si no, búsqueda por título+año con coincidencia
        exacta de año y título ≥ 0,9. Sin año o sin coincidencia clara: al informe, no se adivina."""
        base = Path(raiz)
        if not base.is_dir():
            self.inf.avisos.append(f"No existe la raíz a escanear {raiz}")
            return
        conocidas = set((await self.s.execute(select(Fichero.ruta))).scalars())
        for video in ficheros_video(base):
            ruta = str(video)
            if ruta in conocidas:
                continue
            self.inf.disco["vistos"] += 1
            carpeta = video.parent
            # La película puede estar en su carpeta (Ghibli/Cuentos de Terramar (2006)/x.mkv) o suelta
            # en una carpeta de colección (Ghibli/Cuentos de Terramar (2006).mkv): se prueban la
            # carpeta y el nombre del fichero, primero los que llevan año.
            nombres = [n for n in dict.fromkeys([carpeta.name if carpeta != base else "", video.stem]) if n]
            nombres.sort(key=lambda n: parsear_release(n).anio is None)
            tmdb, suelta, sin_anio = None, False, False
            for n in nombres:
                tmdb = tmdb_de_carpeta(n) or await self._buscar_peli(n)
                if tmdb:
                    suelta = n == video.stem and carpeta != base and n != carpeta.name
                    sin_anio = not tmdb_de_carpeta(n) and parsear_release(n).anio is None
                    break
            if not tmdb:
                self.inf.disco["no_reconocidos"] += 1
                self.inf.no_reconocidos.append(ruta)
                continue
            try:
                async with self.s.begin_nested():
                    fila, nueva = await self._obra("pelicula", tmdb, vigilada=False)
                    if fila.raiz is None:
                        fila.raiz = str(carpeta if suelta or carpeta == base else carpeta.parent)
                    st = video.stat()
                    info = parsear_release(video.name)
                    self.s.add(Fichero(obra_id=fila.id, ruta=ruta, tamano=st.st_size, dispositivo=st.st_dev,
                                       inodo=st.st_ino, calidad=calidad_de(info.model_dump()) or None))
                    await self.s.flush()
            except (ErrorTMDB, httpx.HTTPError) as e:
                self.inf.disco["no_reconocidos"] += 1
                self.inf.no_reconocidos.append(f"{ruta} ({e})")
                continue
            conocidas.add(ruta)
            self.inf.disco["reconocidos"] += 1
            if sin_anio:
                self.inf.reconocidos_sin_anio.append(f"{ruta} → {fila.titulo} ({fila.anio}) tmdb {tmdb}")
            self.inf.ficheros["nuevos"] += 1
            self.inf.peliculas["nuevas" if nueva else "existentes"] += 1

    async def _buscar_peli(self, nombre: str) -> int | None:
        """Con año: año exacto (±1 por estrenos locales) y título ≥ 0,9. Sin año: solo si el
        título coincide exactamente (normalizado) con uno y solo uno de los 5 primeros resultados."""
        info = parsear_release(nombre)
        if not info.titulo:
            return None
        try:
            datos = await self.cat.tmdb.buscar("movie", info.titulo, info.anio)
            if info.anio and not datos.get("results"):  # TMDB filtra por año de estreno principal
                datos = await self.cat.tmdb.buscar("movie", info.titulo)
        except ErrorTMDB:
            return None
        objetivo = normalizar(info.titulo)
        resultados = (datos.get("results") or [])[:5]

        def mejor(r: dict) -> float:
            return max(similitud(objetivo, normalizar(t)) for t in (r.get("title") or "", r.get("original_title") or ""))

        if info.anio:
            candidatos = []
            for r in resultados:
                anio = (r.get("release_date") or "")[:4]
                if anio.isdigit() and abs(int(anio) - info.anio) <= 1 and mejor(r) >= 0.9:
                    candidatos.append((anio != str(info.anio), -mejor(r), int(r["id"])))
            return min(candidatos)[2] if candidatos else None
        exactos = [int(r["id"]) for r in resultados if mejor(r) == 1.0]
        return exactos[0] if len(exactos) == 1 else None

    async def _tmdb_serie(self, sr: f.SerieArr) -> tuple[int | None, str]:
        carpeta = tmdb_de_carpeta(sr.ruta)
        por_tvdb = None
        if sr.tvdb_id:
            try:
                datos = await self.cat.tmdb.buscar_externo(str(sr.tvdb_id), "tvdb_id")
                if datos.get("tv_results"):
                    por_tvdb = int(datos["tv_results"][0]["id"])
            except ErrorTMDB as e:
                self.inf.avisos.append(f"{sr.titulo}: /find tvdb {sr.tvdb_id} falló ({e})")
        if carpeta:
            if por_tvdb and por_tvdb != carpeta:
                self.inf.avisos.append(f"{sr.titulo}: carpeta tmdb-{carpeta}, TVDB {sr.tvdb_id} → {por_tvdb}; "
                                       "manda la carpeta")
            return carpeta, "carpeta"
        if por_tvdb:
            return por_tvdb, "tvdb"
        if sr.tmdb_id:
            return sr.tmdb_id, "sonarr"
        if sr.imdb_id:
            try:
                datos = await self.cat.tmdb.buscar_externo(sr.imdb_id, "imdb_id")
                if datos.get("tv_results"):
                    return int(datos["tv_results"][0]["id"]), "imdb"
            except ErrorTMDB:
                pass
        return None, ""

    async def series(self, series: list[f.SerieArr]) -> None:
        vistas: set[int] = set()
        for sr in series:
            self.inf.series["leidas"] += 1
            tmdb, origen = await self._tmdb_serie(sr)
            if not tmdb:
                self._no_casada("sonarr", sr.titulo, sr.ruta, "TMDB no enlaza este tvdb_id", tvdb_id=sr.tvdb_id)
                continue
            try:
                async with self.s.begin_nested():
                    fila, nueva = await self._obra("serie", tmdb, sr.vigilada, refrescar=self.op.refrescar_tmdb)
                    # Sonarr ya lo sabía: SeriesType=2 es anime. Su criterio
                    # manda sobre la regla de géneros de TMDB al migrar.
                    if sr.tipo_serie == 2 and not fila.anime:
                        fila.anime = True
                    self._raiz(fila, sr.ruta)
                    epmap = await self._casar_serie(fila, sr, nueva)
            except (ErrorTMDB, httpx.HTTPError) as e:
                self._no_casada("sonarr", sr.titulo, sr.ruta, str(e), tmdb_id=tmdb)
                continue
            if tmdb in vistas:
                self.inf.series["fusionadas"] += 1
                self.inf.avisos.append(f"{sr.titulo}: varias series de Sonarr van a la misma obra TMDB {tmdb}")
            vistas.add(tmdb)
            self.inf.series["nuevas" if nueva else "existentes"] += 1
            self._obra_serie[sr.id] = (fila.id, epmap)
            log.info("serie %s → tmdb %s (%s)", sr.titulo, tmdb, origen)

    async def _casar_serie(self, fila: Obra, sr: f.SerieArr, nueva: bool) -> dict[tuple[int, int], int]:
        filas = (await self.s.execute(
            select(Episodio, Temporada).join(Temporada, Episodio.temporada_id == Temporada.id)
            .where(Episodio.obra_id == fila.id))).all()
        por_se = {(t.numero, e.numero): e for e, t in filas}
        por_abs = {e.numero_absoluto: e for e, _ in filas if e.numero_absoluto}
        temporadas = {t.numero: t for _, t in filas}
        por_fecha: dict = {}
        for e, t in sorted(filas, key=lambda x: (x[1].numero == 0, x[1].numero, x[0].numero)):
            if e.fecha_emision:
                por_fecha.setdefault(e.fecha_emision, []).append(e)
        sonarr_fecha: dict = {}
        for ep in sorted(sr.episodios, key=lambda x: (x.temporada == 0, x.temporada, x.numero)):
            if ep.fecha:
                sonarr_fecha.setdefault(ep.fecha, []).append(ep)
        mapa = None
        if fila.mapa_temporadas:
            try:
                mapa = MapaTemporadas.model_validate(fila.mapa_temporadas)
            except ValueError:
                mapa = None

        def casar(ep: f.EpisodioArr) -> Episodio | None:
            """Sonarr numera como TVDB. Orden: mapa de temporadas oficiales (TVDB/grupo) →
            S/E si la fecha cuadra → fecha de emisión → S/E → absoluto de Sonarr."""
            if mapa is not None and (a := mapa.a_absoluto(ep.temporada, ep.numero)) and a in por_abs:
                return por_abs[a]
            directo = por_se.get((ep.temporada, ep.numero))
            if directo is not None and (not ep.fecha or not directo.fecha_emision
                                        or ep.fecha == directo.fecha_emision):
                return directo
            if ep.fecha and (cands := por_fecha.get(ep.fecha)):
                if len(cands) == 1:
                    return cands[0]
                hermanos = sonarr_fecha.get(ep.fecha, [])
                if len(hermanos) == len(cands):  # varios cortos el mismo día: mismo orden
                    return cands[hermanos.index(ep)]
            if directo is not None:
                return directo
            return por_abs.get(ep.absoluto) if ep.absoluto else None

        if nueva:  # vigilancia de Sonarr solo en obras creadas ahora
            for numero, vigilada in sr.temporadas.items():
                t = temporadas.get(numero)
                if t is not None:
                    t.vigilada = vigilada and sr.vigilada
                    for e, tt in filas:
                        if tt is t:
                            e.vigilado = t.vigilada
            for ep in sr.episodios:
                e = casar(ep)
                if e is not None:
                    e.vigilado = ep.vigilado and sr.vigilada

        por_fichero: dict[int, list[f.EpisodioArr]] = {}
        for ep in sr.episodios:
            if ep.fichero_id:
                por_fichero.setdefault(ep.fichero_id, []).append(ep)
        for fid, fich in sr.ficheros.items():
            eps = por_fichero.get(fid, [])
            if len(eps) > 1:
                self.inf.ficheros["multiepisodio"] += 1
            destino = casar(eps[0]) if eps else None
            if destino is None:
                self.inf.ficheros["episodio_sin_casar"] += 1
                self.inf.episodios_sin_casar.append({
                    "serie": sr.titulo, "tmdb_id": fila.tmdb_id, "ruta": mapear(fich.ruta, self.op.rutas),
                    "sonarr": [f"S{e.temporada:02d}E{e.numero:02d}" for e in eps],
                    "absoluto": [e.absoluto for e in eps if e.absoluto],
                })
            else:
                self.inf.ficheros["episodio_casado"] += 1
            await self._fichero(fila, destino.id if destino else None, fich)
        return {(t.numero, e.numero): e.id for e, t in filas}

    async def _fichero(self, obra: Obra, episodio_id: int | None, fich: f.FicheroArr) -> None:
        ruta = mapear(fich.ruta, self.op.rutas)
        existe = (await self.s.execute(select(Fichero).where(Fichero.ruta == ruta))).scalar_one_or_none()
        if existe is not None:
            if episodio_id and existe.obra_id == obra.id and existe.episodio_id != episodio_id:
                self.inf.ficheros["recasados"] += 1  # sin episodio o mal casado con reglas anteriores
                existe.episodio_id = episodio_id
            self.inf.ficheros["existentes"] += 1
            return
        dispositivo = inodo = None
        tamano = fich.tamano
        try:
            st = os.stat(ruta)
            dispositivo, inodo, tamano = st.st_dev, st.st_ino, st.st_size
        except OSError:
            if self.op.comprobar_disco:
                self.inf.ficheros["ausentes_en_disco"] += 1
                self.inf.ausentes.append(ruta)
                return
        self.s.add(Fichero(
            obra_id=obra.id, episodio_id=episodio_id, ruta=ruta, tamano=tamano, calidad=fich.calidad,
            duracion_seg=fich.duracion_seg, audio=fich.audio, subs=fich.subs, dispositivo=dispositivo, inodo=inodo,
        ))
        await self.s.flush()
        self.inf.ficheros["nuevos"] += 1

    # ---------------- descargas en curso ----------------
    async def adoptar(self, grabs: list[f.GrabArr]) -> None:
        try:
            cli = await clientes_desc.por_defecto(self.s)
        except ErrorCliente:
            self.inf.avisos.append("Sin cliente de descargas activo: no se adoptan las descargas en curso")
            return
        conf = clientes_desc.ajustes_de(cli)
        for g in grabs:
            if (await self.s.execute(select(Descarga.id).where(Descarga.hash == g.hash))).scalar_one_or_none():
                continue
            if g.pelicula_id is not None:
                obra_id, ep_id, tipo = self._obra_peli.get(g.pelicula_id), None, "pelicula"
            else:
                obra_id, epmap = self._obra_serie.get(g.serie_id, (None, {}))
                ep_id = epmap.get((g.temporada, g.episodio)) if g.temporada is not None else None
                tipo = "serie"
            if obra_id is None:
                continue
            carpeta, etiqueta = conf.categoria(tipo)
            self.s.add(Descarga(hash=g.hash, obra_id=obra_id, episodio_id=ep_id, nombre=g.titulo[:1000],
                                estado="descargando", carpeta=carpeta, etiqueta=etiqueta, cliente_id=cli.id,
                                propia=False))
            await self.s.flush()
            self.inf.descargas_adoptadas.append({"hash": g.hash, "nombre": g.titulo})

    # ---------------- clientes de descarga ----------------
    async def clientes(self, lista: list[f.ClienteArr], mapeos: list[f.MapeoArr]) -> None:
        """Da de alta los clientes Transmission/qBittorrent de Sonarr/Radarr (uno por URL). La
        etiqueta y la carpeta de Sonarr van a «serie», las de Radarr a «pelicula»."""
        tipo_obra = {"sonarr": "serie", "radarr": "pelicula"}
        for ca in lista:
            tipo = {"Transmission": "transmission", "QBittorrent": "qbittorrent"}.get(ca.implementacion)
            if tipo is None:
                self.inf.clientes.append({"nombre": ca.nombre, "resultado": "no soportado", "tipo": ca.implementacion})
                continue
            fila = (await self.s.execute(select(Cliente).where(Cliente.url == ca.url))).scalar_one_or_none()
            nueva = fila is None
            if nueva:
                nombre = ca.nombre
                if (await self.s.execute(select(Cliente.id).where(Cliente.nombre == nombre))).scalar_one_or_none():
                    nombre = f"{ca.nombre} ({ca.origen})"
                seccion = "cliente_" + re.sub(r"[^a-z0-9]+", "_", nombre.lower()).strip("_")
                fila = Cliente(nombre=nombre, tipo=tipo, url=ca.url, secreto_ref=seccion, ajustes={},
                               prioridad=ca.prioridad, activo=ca.activo)
                self.s.add(fila)
            if fila.secreto_ref and (ca.usuario or ca.password):
                dest = self._secretos.setdefault(fila.secreto_ref, {})
                if ca.usuario:
                    dest.setdefault("usuario", ca.usuario)
                if ca.password:
                    dest.setdefault("password", ca.password)
            aj = dict(fila.ajustes or {})
            cats = dict(aj.get("categorias") or {})
            if (ca.categoria or ca.carpeta) and tipo_obra[ca.origen] not in cats:
                cat = {k: v for k, v in (("etiqueta", ca.categoria), ("carpeta", ca.carpeta)) if v}
                cats[tipo_obra[ca.origen]] = cat
            if cats:
                aj["categorias"] = cats
            host = re.sub(r"^https?://([^:/]+).*$", r"\1", ca.url)
            for m in mapeos:
                if m.host == host and "mapeo_rutas" not in aj:
                    aj["mapeo_rutas"] = {"remota": m.remota, "local": mapear(m.local, self.op.rutas)}
            fila.ajustes = aj
            await self.s.flush()
            self.inf.clientes.append({"nombre": fila.nombre, "resultado": "creado" if nueva else "actualizado",
                                      "id": fila.id, "tipo": tipo, "url": ca.url})
        if not mapeos and lista:
            self.inf.avisos.append("Clientes de descarga importados sin mapeo de rutas: revisa en la GUI que la "
                                   "ruta que ve el cliente coincida con la de este contenedor")
        self.inf.secretos = [f"{sec}.{k}" for sec, d in self._secretos.items() for k in d]

    # ---------------- Prowlarr ----------------
    async def indexadores(self, lista: list[f.IndexadorProwlarr]) -> None:
        for ix in lista:
            defn = DEFINICIONES.get(ix.definicion or "")
            if ix.implementacion != "Cardigann" or defn is None:
                self.inf.indexadores.append({"nombre": ix.nombre, "resultado": "no soportado",
                                             "definicion": ix.definicion or ix.implementacion})
                continue
            tipo, seccion, claves, url_defecto = defn
            for clave, campo in claves.items():
                valor = ix.campos.get(campo)
                if valor not in (None, ""):
                    self._secretos.setdefault(seccion, {})[clave] = str(valor)
                else:
                    self.inf.avisos.append(f"{ix.nombre}: Prowlarr no tiene «{campo}»")
            existe = (await self.s.execute(select(Indexador).where(Indexador.nombre == ix.nombre))).scalar_one_or_none()
            if existe is not None:
                self.inf.indexadores.append({"nombre": ix.nombre, "resultado": "ya existía", "id": existe.id})
                continue
            ajustes: dict = {}
            if ix.seed_ratio is not None:
                ajustes["seed_ratio"] = ix.seed_ratio
            if ix.campos.get("freeleech"):
                ajustes["freeleech"] = True
            if tipo == "hdolimpo" and "single_file_release_use_filename" in ix.campos:
                ajustes["single_file_release_use_filename"] = bool(ix.campos["single_file_release_use_filename"])
            for sel in ("sort", "type"):
                if ix.campos.get(sel) not in (None, 0, "0"):
                    self.inf.avisos.append(f"{ix.nombre}: «{sel}» = {ix.campos[sel]} en Prowlarr; aquí se usa el "
                                           "orden por defecto (fecha descendente)")
            defecto = PRESUPUESTO_DEFECTO["automatismo"][0]
            if ix.max_consultas is None or ix.max_grabs is None:
                self.inf.avisos.append(f"{ix.nombre}: sin límite en Prowlarr; se pone el de por defecto "
                                       f"({defecto['max_consultas']}/{defecto['max_grabs']} al día)")
            fila = Indexador(
                nombre=ix.nombre, tipo=tipo, url_base=ix.url_base or url_defecto, ajustes=ajustes,
                secreto_ref=seccion, perfil_huella="automatismo", prioridad=ix.prioridad, activo=ix.activo,
            )
            fila.presupuestos = [Presupuesto(
                ventana_segundos=ix.ventana_segundos if ix.max_consultas is not None else defecto["ventana_segundos"],
                max_consultas=ix.max_consultas if ix.max_consultas is not None else defecto["max_consultas"],
                max_grabs=ix.max_grabs if ix.max_grabs is not None else defecto["max_grabs"],
                intervalo_min_segundos=defecto["intervalo_min_segundos"],
            )]
            self.s.add(fila)
            await self.s.flush()
            self.inf.indexadores.append({
                "nombre": ix.nombre, "resultado": "creado", "id": fila.id, "tipo": tipo,
                "limites": f"{fila.presupuestos[0].max_consultas}/{fila.presupuestos[0].max_grabs} "
                           f"cada {fila.presupuestos[0].ventana_segundos // 3600} h",
            })
        self.inf.secretos = [f"{sec}.{k}" for sec, d in self._secretos.items() for k in d]

    def _escribir_secretos(self) -> None:
        if not self._secretos:
            return
        if self.op.secretos_salida is None:
            self.inf.avisos.append("Credenciales leídas pero sin --secretos-salida: no se guardan")
            return
        añadidas = fusionar_secretos(self.op.secretos_salida, self._secretos)
        self.inf.secretos = añadidas

    # ---------------- Seerr ----------------
    async def usuarios(self, lista: list[f.UsuarioSeerr]) -> None:
        for u in lista:
            nombre = self.op.mapa_usuarios.get(u.nombre, u.nombre)
            fila = (await self.s.execute(select(Usuario).where(Usuario.usuario == nombre))).scalar_one_or_none()
            if fila is not None:
                self._usuarios[u.id] = fila.id
                self.inf.usuarios.append({"seerr": u.nombre, "usuario": nombre, "resultado": "ya existía"})
                continue
            clave = _secrets.token_urlsafe(12)
            fila = Usuario(usuario=nombre, password_hash=seg.hash_password(clave), rol="admin" if u.admin else "usuario")
            self.s.add(fila)
            await self.s.flush()
            self._usuarios[u.id] = fila.id
            self._credenciales.append((nombre, clave))
            self.inf.usuarios.append({"seerr": u.nombre, "usuario": nombre, "rol": fila.rol, "resultado": "creado"})

    def _escribir_credenciales(self) -> None:
        if not self._credenciales:
            return
        if self.op.credenciales_salida is None:
            self.inf.avisos.append("Usuarios creados sin --credenciales: pon su contraseña desde Usuarios")
            return
        p = self.op.credenciales_salida
        p.parent.mkdir(parents=True, exist_ok=True)
        lineas = [f"{u}\t{c}" for u, c in self._credenciales]
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lineas) + "\n")
        os.chmod(p, 0o600)

    async def _estado_peticion(self, p: f.PeticionSeerr, obra: Obra) -> str:
        """Seerr deja las peticiones en «aprobada» para siempre aunque la obra ya esté
        (solo las versiones nuevas usan «completada»). Aprobada + media disponible o
        parcialmente disponible, o con ficheros ya importados = histórica: «disponible»."""
        estado = ESTADOS_SEERR.get(p.estado, "pendiente")
        if estado == "aprobada":
            if p.estado_media in MEDIA_EN_BIBLIOTECA:
                return "disponible"
            if (await self.s.execute(select(Fichero.id).where(Fichero.obra_id == obra.id).limit(1))).first():
                return "disponible"
        return estado

    async def peticiones(self, lista: list[f.PeticionSeerr]) -> None:
        for p in lista:
            self.inf.peticiones["leidas"] += 1
            tipo = "pelicula" if p.tipo == "movie" else "serie"
            try:
                async with self.s.begin_nested():
                    obra, _ = await self._obra(tipo, p.tmdb_id)
            except (ErrorTMDB, httpx.HTTPError) as e:
                self.inf.peticiones["sin_obra"] += 1
                self._no_casada("seerr", f"{tipo} tmdb {p.tmdb_id}", "", str(e), tmdb_id=p.tmdb_id)
                continue
            usuario_id = self._usuarios.get(p.usuario_id) if p.usuario_id else None
            estado = await self._estado_peticion(p, obra)
            existe = (await self.s.execute(select(Peticion).where(
                Peticion.obra_id == obra.id,
                Peticion.usuario_id.is_(None) if usuario_id is None else Peticion.usuario_id == usuario_id,
            ))).scalars().first()
            if existe:
                # Reproceso: corrige las importadas que quedaron «aprobada» aunque ya estaban en la biblioteca.
                if (existe.motivo or "").startswith("Importada de Seerr") and existe.estado in ESTADOS_ACTIVOS \
                        and estado == "disponible":
                    existe.estado = "disponible"
                    self.inf.peticiones["corregidas"] += 1
                self.inf.peticiones["existentes"] += 1
                continue
            fila = Peticion(obra_id=obra.id, usuario_id=usuario_id, estado=estado,
                            motivo=f"Importada de Seerr (#{p.id})")
            if p.creada:
                fila.creada = p.creada
            if estado in ("aprobada", "disponible"):
                fila.aprobada_por = self._usuarios.get(p.modificada_por) if p.modificada_por else None
                fila.aprobada_en = p.actualizada or p.creada
            fila.temporadas = [PeticionTemporada(numero=n) for n in p.temporadas] if tipo == "serie" else []
            self.s.add(fila)
            await self.s.flush()
            self.inf.peticiones["nuevas"] += 1


# ---------------- secretos ----------------
def _toml_str(v: str) -> str:
    return json.dumps(v, ensure_ascii=False)


def fusionar_secretos(ruta: Path, nuevos: dict[str, dict[str, str]]) -> list[str]:
    """Añade al TOML las claves que falten, sin tocar las que ya hay ni sus comentarios.
    Devuelve las claves añadidas (sección.clave). Fichero 0600."""
    texto = ruta.read_text("utf-8") if ruta.is_file() else ""
    actual = tomllib.loads(texto) if texto else {}
    lineas = texto.splitlines()
    añadidas: list[str] = []
    for seccion, claves in nuevos.items():
        faltan = {k: v for k, v in claves.items() if k not in (actual.get(seccion) or {})}
        if not faltan:
            continue
        nuevas = [f"{k} = {_toml_str(v)}" for k, v in faltan.items()]
        cabecera = next((i for i, l in enumerate(lineas) if l.strip() == f"[{seccion}]"), None)
        if cabecera is None:
            if lineas and lineas[-1].strip():
                lineas.append("")
            lineas += [f"[{seccion}]", *nuevas]
        else:
            lineas[cabecera + 1:cabecera + 1] = nuevas
        añadidas += [f"{seccion}.{k}" for k in faltan]
    if añadidas:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        contenido = "\n".join(lineas) + "\n"
        tomllib.loads(contenido)  # nunca dejar un TOML roto
        fd = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(contenido)
        os.chmod(ruta, 0o600)
    return añadidas


# ---------------- informe en texto ----------------
def resumen(inf: Informe) -> str:
    l = [f"Importación {'SIMULADA (nada guardado)' if inf.simulado else 'aplicada'}"]
    p, s, fi = inf.peliculas, inf.series, inf.ficheros
    l.append(f"Películas: {p['leidas']} leídas, {p['nuevas']} nuevas, {p['existentes']} ya estaban")
    l.append(f"Series: {s['leidas']} leídas, {s['nuevas']} nuevas, {s['existentes']} ya estaban, "
             f"{s['fusionadas']} fusionadas")
    l.append(f"Ficheros: {fi['nuevos']} nuevos, {fi['existentes']} ya estaban, {fi['ausentes_en_disco']} no están "
             f"en disco; episodios casados {fi['episodio_casado']}, sin casar {fi['episodio_sin_casar']}, "
             f"multiepisodio {fi['multiepisodio']}, recasados {fi['recasados']}")
    for c in inf.clientes:
        l.append(f"Cliente de descargas {c['nombre']}: {c['resultado']}" + (f" ({c['url']})" if c.get("url") else ""))
    for ix in inf.indexadores:
        l.append(f"Indexador {ix['nombre']}: {ix['resultado']}" + (f" ({ix['limites']})" if ix.get("limites") else ""))
    if inf.secretos:
        l.append(f"Secretos: {', '.join(inf.secretos)}")
    for u in inf.usuarios:
        l.append(f"Usuario {u['usuario']} (Seerr {u['seerr']}): {u['resultado']}")
    q = inf.peticiones
    l.append(f"Peticiones: {q['leidas']} leídas, {q['nuevas']} nuevas, {q['existentes']} ya estaban, "
             f"{q['sin_obra']} sin obra, {q['corregidas']} corregidas a disponible")
    l.append(f"Descargas en curso adoptadas (ajenas, nunca se quitan): {len(inf.descargas_adoptadas)}")
    d = inf.disco
    if d["vistos"]:
        l.append(f"Películas en disco fuera de Radarr: {d['vistos']} vistas, {d['reconocidos']} reconocidas, "
                 f"{d['no_reconocidos']} sin reconocer")
    if inf.no_casadas:
        l.append(f"\nNO CASADAS ({len(inf.no_casadas)}):")
        l += [f"  [{n['origen']}] {n['titulo']} — {n['motivo']} ({n['ruta']})" for n in inf.no_casadas]
    if inf.episodios_sin_casar:
        l.append(f"\nFICHEROS SIN EPISODIO TMDB ({len(inf.episodios_sin_casar)}):")
        l += [f"  {e['serie']} {','.join(e['sonarr'])}: {e['ruta']}" for e in inf.episodios_sin_casar]
    if inf.reconocidos_sin_anio:
        l.append(f"\nPELÍCULAS CASADAS SIN AÑO, REVISAR ({len(inf.reconocidos_sin_anio)}):")
        l += [f"  {r}" for r in inf.reconocidos_sin_anio]
    if inf.no_reconocidos:
        l.append(f"\nVÍDEOS EN DISCO SIN PELÍCULA TMDB ({len(inf.no_reconocidos)}):")
        l += [f"  {r}" for r in inf.no_reconocidos]
    if inf.ausentes:
        l.append(f"\nNO ESTÁN EN DISCO ({len(inf.ausentes)}), primeros 20:")
        l += [f"  {r}" for r in inf.ausentes[:20]]
    if inf.avisos:
        l.append(f"\nAVISOS ({len(inf.avisos)}):")
        l += [f"  {a}" for a in inf.avisos]
    return "\n".join(l)
