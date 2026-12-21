"""Recomendaciones desde la propia biblioteca (sin servicios nuevos).

La idea: la biblioteca de Javier ya dice qué le gusta. Este módulo la
destila en un perfil (géneros por tipo con peso, décadas, idiomas, peso
del anime, nota media) y en obras semilla (las series con más episodios
en disco, las películas que tiene, lo visto últimamente en Plex), pide a
TMDB lo afín a esas semillas (recommendations + similar), lo que AniList
recomienda para su anime y un discover de superproducciones con sus
géneros, puntúa cada candidato contra el perfil y monta las estanterías
de la portada. Todo lo que ya es obra (biblioteca o petición) queda
fuera, con dos matices: la serie a medias se queda como parcial
completable, y otra edición de algo que ya tiene se queda avisando de
la suya (el cruce es por id y también por título, porque TMDB da un id
distinto a cada edición). El resultado se guarda en sistema.ajuste
(«recomendaciones.v1»)
y la portada lo lee de ahí: el trabajo semanal `catalogo.recomendaciones`
lo refresca y hay un refresco manual desde la API.

Fuentes: solo las que Sparrow ya usa (TMDB con su token, AniList sin
clave, Plex de casa si está configurado). Nada de pago ni registros.
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow import ajustes_app
from sparrow.models import Ajuste
from sparrow.models import biblioteca as b
from sparrow.models import catalogo as m
from sparrow.secretos import secreto

from . import dependencias
from .estado import estados
from .modelos import ResultadoBusqueda, TipoObra
from .normalizar import normalizar
from .servicio import Catalogo, resumen_desde_tmdb

log = logging.getLogger(__name__)

CLAVE_AJUSTE = "recomendaciones.v1"
LIMITE_SECCION = 20
NOTA_MINIMA = 6.0
VOTOS_MINIMOS = 25


# --- Perfil -----------------------------------------------------------------

@dataclass
class DatosObra:
    """Una obra de la biblioteca con lo que TMDB sabe de ella."""
    tipo: TipoObra
    tmdb_id: int
    titulo: str
    titulo_original: str | None = None
    anio: int | None = None
    idioma_original: str | None = None
    anime: bool = False
    generos: list[int] = field(default_factory=list)
    nota: float | None = None
    votos: int = 0
    episodios_en_disco: int = 0
    tiene_ficheros: bool = False
    anilist_id: int | None = None


@dataclass
class Perfil:
    total: int = 0
    series: int = 0
    peliculas: int = 0
    anime_series: int = 0
    anime_peliculas: int = 0
    nota_media: float | None = None
    generos_serie: dict[int, float] = field(default_factory=dict)     # id -> peso 0..1
    generos_pelicula: dict[int, float] = field(default_factory=dict)
    nombres_generos: dict[int, str] = field(default_factory=dict)
    decadas: dict[str, int] = field(default_factory=dict)
    idiomas: dict[str, int] = field(default_factory=dict)
    semillas_series: list[DatosObra] = field(default_factory=list)    # sin anime
    semillas_anime: list[DatosObra] = field(default_factory=list)
    semillas_peliculas: list[DatosObra] = field(default_factory=list)
    vistas_recientes: list[str] = field(default_factory=list)         # títulos, de Plex


def peso_semilla(o: DatosObra, vistas: set[str]) -> float:
    """Cuánto dice una obra de los gustos: en series manda lo que hay en
    disco (una serie con 200 episodios pesa más que una con 3); lo visto
    últimamente en Plex multiplica."""
    if o.tipo == TipoObra.SERIE:
        peso = 1.0 + math.log10(1 + o.episodios_en_disco)
    else:
        # Película: tenerla en disco manda; la nota y los votos de TMDB
        # desempatan (una superproducción que tiene dice más que un
        # estreno vigilado que aún no ha llegado).
        peso = (1.0 if o.tiene_ficheros else 0.2) + (o.nota or 0.0) / 20 + min(o.votos, 10000) / 20000
    claves = {normalizar(o.titulo)} | ({normalizar(o.titulo_original)} if o.titulo_original else set())
    if claves & vistas:
        peso *= 2.5
    return peso


def construir_perfil(obras: list[DatosObra], vistas: set[str] | None = None) -> Perfil:
    vistas = vistas or set()
    p = Perfil(total=len(obras))
    notas: list[float] = []
    bruto: dict[TipoObra, Counter] = {TipoObra.SERIE: Counter(), TipoObra.PELICULA: Counter()}
    for o in obras:
        if o.tipo == TipoObra.SERIE:
            p.series += 1
            p.anime_series += 1 if o.anime else 0
        else:
            p.peliculas += 1
            p.anime_peliculas += 1 if o.anime else 0
        w = peso_semilla(o, vistas)
        for g in o.generos:
            bruto[o.tipo][g] += w
        if o.anio:
            p.decadas[str(o.anio // 10 * 10)] = p.decadas.get(str(o.anio // 10 * 10), 0) + 1
        if o.idioma_original:
            p.idiomas[o.idioma_original] = p.idiomas.get(o.idioma_original, 0) + 1
        if o.nota:
            notas.append(o.nota)
    for tipo, destino in ((TipoObra.SERIE, p.generos_serie), (TipoObra.PELICULA, p.generos_pelicula)):
        if bruto[tipo]:
            maximo = max(bruto[tipo].values())
            destino.update({g: round(v / maximo, 4) for g, v in bruto[tipo].items()})
    p.nota_media = round(sum(notas) / len(notas), 2) if notas else None
    series = sorted((o for o in obras if o.tipo == TipoObra.SERIE and not o.anime),
                    key=lambda o: -peso_semilla(o, vistas))
    p.semillas_series = series[:10]
    p.semillas_anime = sorted((o for o in obras if o.anime),
                              key=lambda o: -peso_semilla(o, vistas))[:8]
    p.semillas_peliculas = sorted((o for o in obras if o.tipo == TipoObra.PELICULA and not o.anime),
                                  key=lambda o: -peso_semilla(o, vistas))[:10]
    return p


def perfil_a_json(p: Perfil) -> dict:
    def top_generos(pesos: dict[int, float], n: int = 5) -> list[str]:
        return [p.nombres_generos.get(g, str(g)) for g, _ in sorted(pesos.items(), key=lambda kv: -kv[1])[:n]]

    return {
        "obras": p.total, "series": p.series, "peliculas": p.peliculas,
        "anime_series": p.anime_series, "anime_peliculas": p.anime_peliculas,
        "nota_media": p.nota_media,
        "generos_series": top_generos(p.generos_serie),
        "generos_peliculas": top_generos(p.generos_pelicula),
        "decadas": dict(sorted(p.decadas.items(), key=lambda kv: -kv[1])[:4]),
        "idiomas": dict(sorted(p.idiomas.items(), key=lambda kv: -kv[1])[:4]),
        "semillas_series": [o.titulo for o in p.semillas_series[:5]],
        "semillas_anime": [o.titulo for o in p.semillas_anime[:5]],
        "semillas_peliculas": [o.titulo for o in p.semillas_peliculas[:5]],
        "vistas_recientes": p.vistas_recientes,
    }


# --- Candidatos ---------------------------------------------------------------

@dataclass
class Candidato:
    item: ResultadoBusqueda
    generos: list[int] = field(default_factory=list)
    votos: int = 0
    motivo: str = ""
    semillas: int = 1

    @property
    def clave(self) -> tuple[TipoObra, int]:
        return (self.item.tipo, self.item.tmdb_id)


def puntuar(generos: list[int], tipo: TipoObra, nota: float | None, popularidad: float, perfil: Perfil) -> float:
    """Afinidad con el perfil (géneros que más pesan en su biblioteca),
    con la nota de TMDB y un poco de popularidad."""
    pesos = perfil.generos_serie if tipo == TipoObra.SERIE else perfil.generos_pelicula
    if generos and pesos:
        afines = sorted((pesos.get(g, 0.0) for g in generos), reverse=True)[:2]
        afinidad = sum(afines) / len(afines)
    else:
        afinidad = 0.0
    return round(0.6 * afinidad + 0.3 * (nota or 0.0) / 10 + 0.1 * min(popularidad, 100) / 100, 4)


def vale(c: Candidato, nota_minima: float = NOTA_MINIMA, votos_minimos: int = VOTOS_MINIMOS) -> bool:
    return (c.item.nota or 0.0) >= nota_minima and c.votos >= votos_minimos


def ordenar(cands: list[Candidato], perfil: Perfil, series_primero: bool = False) -> list[Candidato]:
    """Ordena por puntuación; aparecer en varias semillas suma."""
    for c in cands:
        c.item.puntuacion = round(
            puntuar(c.generos, c.item.tipo, c.item.nota, c.item.popularidad, perfil)
            + 0.05 * min(c.semillas - 1, 3), 4)
        c.item.motivo = c.motivo
    return sorted(cands, key=lambda c: (c.item.tipo != TipoObra.SERIE if series_primero else False,
                                        -c.item.puntuacion, -(c.item.nota or 0)))


def fusionar(destino: dict[tuple[TipoObra, int], Candidato], nuevos: list[Candidato]) -> None:
    for c in nuevos:
        previo = destino.get(c.clave)
        if previo is None:
            destino[c.clave] = c
        else:
            previo.semillas += 1


def sin_repetir(secciones: list[tuple[str, str, list[Candidato]]]) -> list[tuple[str, str, list[Candidato]]]:
    """Una obra solo aparece en la primera estantería que la reclama."""
    vistos: set[tuple[TipoObra, int]] = set()
    res = []
    for sid, titulo, cands in secciones:
        unicos = [c for c in cands if c.clave not in vistos]
        vistos.update(c.clave for c in unicos)
        res.append((sid, titulo, unicos))
    return res


def _candidato(item: dict, tipo: TipoObra, motivo: str) -> Candidato:
    r = resumen_desde_tmdb(item, tipo)
    return Candidato(item=r, generos=list(item.get("genre_ids") or []),
                     votos=item.get("vote_count") or 0, motivo=motivo)


# --- Cruce por título ---------------------------------------------------------
#
# TMDB trata cada remake o reinicio como una obra distinta, con su propio
# id: la exclusión por (tipo, tmdb_id) no ve que «Las Tortugas Ninja» de
# 2012 es otra edición de la de 1987 que ya está en la biblioteca. Este
# segundo cruce casa por título normalizado (título, título original y la
# tabla de alias) dentro del mismo tipo y decide: excluir lo que ya está
# resuelto en la misma edición, avisar de la edición que sí tiene, o
# marcar como parcial completable lo que está a medias.

@dataclass
class ObraEnBiblioteca:
    """Una obra suya con su estado, para cruzar candidatos por título."""
    obra_id: int
    tipo: TipoObra
    tmdb_id: int
    titulo: str
    titulo_original: str | None = None
    anio: int | None = None
    estado: str = "no_disponible"
    faltan_emitidos: int = 0
    faltan_temporadas: list[int] = field(default_factory=list)
    en_emision: bool = False


async def _biblioteca_detalle(s: AsyncSession) -> tuple[dict[tuple[TipoObra, int], ObraEnBiblioteca],
                                                        dict[tuple[TipoObra, str], list[ObraEnBiblioteca]]]:
    """Todas las obras con su estado, indexadas por id y por título
    normalizado (título, título original y alias guardados)."""
    filas = (await s.execute(select(m.Obra))).scalars().all()
    est = await estados(s, [(TipoObra(f.tipo), f.tmdb_id) for f in filas], por_temporada=True)
    por_id: dict[tuple[TipoObra, int], ObraEnBiblioteca] = {}
    for f in filas:
        e = est.get((TipoObra(f.tipo), f.tmdb_id))
        por_id[(TipoObra(f.tipo), f.tmdb_id)] = ObraEnBiblioteca(
            obra_id=f.id, tipo=TipoObra(f.tipo), tmdb_id=f.tmdb_id, titulo=f.titulo,
            titulo_original=f.titulo_original, anio=f.anio,
            estado=e.estado if e else "no_disponible",
            faltan_emitidos=e.faltan_emitidos if e else 0,
            faltan_temporadas=sorted(n for n, v in (e.faltan_por_temporada or {}).items() if v > 0) if e else [],
            en_emision=e.en_emision if e else False)
    indice: dict[tuple[TipoObra, str], list[ObraEnBiblioteca]] = {}

    def agrega(obra: ObraEnBiblioteca, clave: str | None) -> None:
        if clave:
            lista = indice.setdefault((obra.tipo, clave), [])
            if all(o.obra_id != obra.obra_id for o in lista):
                lista.append(obra)

    for obra in por_id.values():
        agrega(obra, normalizar(obra.titulo))
        agrega(obra, normalizar(obra.titulo_original) if obra.titulo_original else None)
    por_obra_id = {o.obra_id: o for o in por_id.values()}
    for obra_id, normalizado in (await s.execute(select(m.Alias.obra_id, m.Alias.titulo_normalizado))).all():
        if obra := por_obra_id.get(obra_id):
            agrega(obra, normalizado)
    return por_id, indice


def _cruce_titulo(item: ResultadoBusqueda,
                  indice: dict[tuple[TipoObra, str], list[ObraEnBiblioteca]]) -> ObraEnBiblioteca | None:
    """La obra suya que casa por título con el candidato, si la hay.
    Si el título casa con varias, manda la parcial (se puede completar);
    luego la del mismo año; luego la primera."""
    claves = {normalizar(item.titulo), normalizar(item.titulo_original)} - {""}
    candidatas: list[ObraEnBiblioteca] = []
    for clave in claves:
        for obra in indice.get((item.tipo, clave), []):
            if obra.tmdb_id != item.tmdb_id and all(o.obra_id != obra.obra_id for o in candidatas):
                candidatas.append(obra)
    if not candidatas:
        return None
    for obra in candidatas:
        if obra.tipo == TipoObra.SERIE and obra.estado == "parcial":
            return obra
    for obra in candidatas:
        if item.anio is not None and obra.anio == item.anio:
            return obra
    return candidatas[0]


def accion_cruce(item: ResultadoBusqueda, obra: ObraEnBiblioteca) -> str:
    """Qué hacer con un candidato que casa por título con una obra suya:
    «parcial» si su obra está a medias (la tarjeta se queda, completable),
    «distintivo» si es otra edición (se queda avisando de la que tiene) y
    «excluir» si es la misma edición y ya está resuelta. El «parcial» de
    estado.py también cubre ficheros sin casar con episodios, sin nada
    que completar (faltan 0): eso cuenta como resuelta, no como a medias."""
    if obra.tipo == TipoObra.SERIE and obra.estado == "parcial" and obra.faltan_emitidos > 0:
        return "parcial"
    if obra.anio is not None and item.anio is not None and obra.anio != item.anio:
        return "distintivo"
    return "excluir"


def _anotar_parcial(item: ResultadoBusqueda, obra: ObraEnBiblioteca, *, su_id: bool) -> None:
    """Marca el candidato como la obra suya a medias: estado parcial, lo
    que falta y, si el id del candidato es el de otra edición, el id de
    la obra suya para que «Completar» pida lo que falta de la buena."""
    item.obra_id = obra.obra_id
    item.en_biblioteca = True
    item.estado = "parcial"
    item.en_emision = obra.en_emision
    item.faltan_emitidos = obra.faltan_emitidos
    item.faltan_temporadas = list(obra.faltan_temporadas)
    item.completar_tmdb_id = None if su_id else obra.tmdb_id


async def aplicar_cruces(s: AsyncSession, items: list[ResultadoBusqueda]) -> list[ResultadoBusqueda]:
    """Segundo cruce para la lectura de recomendaciones, sobre items ya
    pasados por el estado por id: excluye lo que casa por título con la
    misma edición ya resuelta, marca el parcial completable y anota la
    otra edición que sí tiene. Así la lista se comporta igual aunque la
    instantánea sea anterior al arreglo o la biblioteca haya cambiado."""
    if not items:
        return items
    por_id, indice = await _biblioteca_detalle(s)
    res: list[ResultadoBusqueda] = []
    for item in items:
        obra = por_id.get((item.tipo, item.tmdb_id))
        if obra is not None:
            if item.estado == "parcial" and obra.faltan_emitidos == 0:
                continue  # «parcial» sin nada que completar: ya está en la biblioteca
            item.otra_edicion_anio = None
            item.completar_tmdb_id = None
            if item.estado == "parcial":
                item.faltan_temporadas = list(obra.faltan_temporadas)
            res.append(item)
            continue
        obra = _cruce_titulo(item, indice)
        if obra is None:
            res.append(item)
            continue
        accion = accion_cruce(item, obra)
        if accion == "excluir":
            continue
        if accion == "parcial":
            _anotar_parcial(item, obra, su_id=False)
        else:
            item.otra_edicion_anio = obra.anio
        res.append(item)
    return res


# --- Recogida (BD + TMDB + AniList + Plex) ------------------------------------

async def _datos_biblioteca(s: AsyncSession, tmdb) -> tuple[list[DatosObra], set[tuple[TipoObra, int]], dict[int, str],
                                                           dict[tuple[TipoObra, int], ObraEnBiblioteca],
                                                           dict[tuple[TipoObra, str], list[ObraEnBiblioteca]]]:
    filas = (await s.execute(select(m.Obra))).scalars().all()
    ficheros = {r[0]: (r[1], r[2]) for r in (await s.execute(
        select(b.Fichero.obra_id, func.count(b.Fichero.id),
               func.count(b.Fichero.episodio_id)).group_by(b.Fichero.obra_id))).all()}
    nombres: dict[int, str] = {}

    async def detalle(f: m.Obra) -> DatosObra | None:
        tipo = TipoObra(f.tipo)
        eps = ficheros.get(f.id, (0, 0))
        base = DatosObra(tipo=tipo, tmdb_id=f.tmdb_id, titulo=f.titulo, titulo_original=f.titulo_original,
                         anio=f.anio, idioma_original=f.idioma_original, anime=f.anime,
                         episodios_en_disco=eps[1], tiene_ficheros=bool(eps[0]),
                         anilist_id=(f.ids_externos or {}).get("anilist"))
        try:
            d = await tmdb.get(f"/{'tv' if tipo == TipoObra.SERIE else 'movie'}/{f.tmdb_id}")
        except Exception as e:  # noqa: BLE001 - una ficha caída no tumba el perfil
            log.warning("recomendaciones: ficha TMDB %s %s: %s", f.tipo, f.tmdb_id, e)
            return base
        base.generos = [g["id"] for g in d.get("genres", [])]
        base.nota = d.get("vote_average") or None
        base.votos = d.get("vote_count") or 0
        if not base.titulo:
            base.titulo = d.get("name") or d.get("title") or base.titulo
        for g in d.get("genres", []):
            nombres[g["id"]] = g["name"]
        return base

    datos = [d for d in await asyncio.gather(*(detalle(f) for f in filas)) if d is not None]
    excluidos = {(TipoObra(f.tipo), f.tmdb_id) for f in filas}
    por_id, indice = await _biblioteca_detalle(s)
    return datos, excluidos, nombres, por_id, indice


async def _vistas_plex(s: AsyncSession) -> tuple[set[str], list[str]]:
    """Títulos vistos en Plex en los últimos 120 días (solo lectura).
    Devuelve (claves normalizadas, títulos legibles). Sin Plex configurado
    o ante cualquier fallo: vacío, las recomendaciones siguen sin él."""
    cfg = await ajustes_app.leer(s, "plex")
    if not cfg or not cfg.get("url"):
        return set(), []
    try:
        token = secreto("plex.token")
    except Exception:  # noqa: BLE001
        return set(), []
    try:
        async with httpx.AsyncClient(timeout=15.0) as c:
            r = await c.get(f"{cfg['url'].rstrip('/')}/status/sessions/history/all",
                            params={"sort": "viewedAt:desc", "X-Plex-Token": token},
                            headers={"Accept": "application/json"})
            r.raise_for_status()
            items = (r.json().get("MediaContainer") or {}).get("Metadata") or []
    except Exception as e:  # noqa: BLE001
        log.warning("recomendaciones: historial de Plex no disponible: %s", e)
        return set(), []
    limite = datetime.now(UTC) - timedelta(days=120)
    cuenta: Counter = Counter()
    for it in items:
        visto = it.get("viewedAt")
        if not visto or datetime.fromtimestamp(visto, UTC) < limite:
            continue
        titulo = it.get("grandparentTitle") or it.get("title")
        if titulo:
            cuenta[titulo] += 1
    claves = {normalizar(t) for t in cuenta}
    return claves, [t for t, _ in cuenta.most_common(12)]


async def _afines(tmdb, semilla: DatosObra, limite_relaciones: int = 2) -> list[Candidato]:
    tipo_api = "tv" if semilla.tipo == TipoObra.SERIE else "movie"
    res: dict[tuple[TipoObra, int], Candidato] = {}
    for relacion in ("recommendations", "similar")[:limite_relaciones]:
        try:
            datos = await tmdb.afines(tipo_api, semilla.tmdb_id, relacion)
        except Exception as e:  # noqa: BLE001
            log.warning("recomendaciones: %s de %s: %s", relacion, semilla.titulo, e)
            continue
        fusionar(res, [_candidato(i, semilla.tipo, f"Porque tienes {semilla.titulo}")
                       for i in datos.get("results", [])])
    return list(res.values())


async def _de_semillas(tmdb, semillas: list[DatosObra]) -> list[Candidato]:
    res: dict[tuple[TipoObra, int], Candidato] = {}
    for cands in await asyncio.gather(*(_afines(tmdb, s) for s in semillas)):
        fusionar(res, cands)
    return list(res.values())


async def _superproducciones(tmdb, perfil: Perfil) -> list[Candidato]:
    """Discover por los géneros que más pesan, solo títulos muy votados:
    las superproducciones que encajan con la biblioteca."""
    res: dict[tuple[TipoObra, int], Candidato] = {}

    async def por_genero(tipo_api: str, tipo: TipoObra, genero: int) -> list[Candidato]:
        params: dict = {"with_genres": genero, "sort_by": "vote_average.desc",
                        "vote_count.gte": 1200, "vote_average.gte": 7.0,
                        "watch_region": "ES", "with_watch_monetization_types": "flatrate|free|rent|buy|ads"}
        try:
            datos = await tmdb.descubrir(tipo_api, **params)
        except Exception as e:  # noqa: BLE001
            log.warning("recomendaciones: discover %s/%s: %s", tipo_api, genero, e)
            return []
        nombre = perfil.nombres_generos.get(genero, "")
        return [_candidato(i, tipo, f"Superproducción de {nombre.lower()}" if nombre else "Superproducción")
                for i in datos.get("results", [])]

    peticiones = []
    for tipo_api, tipo, pesos in (("tv", TipoObra.SERIE, perfil.generos_serie),
                                  ("movie", TipoObra.PELICULA, perfil.generos_pelicula)):
        for genero, _ in sorted(pesos.items(), key=lambda kv: -kv[1])[:2]:
            peticiones.append(por_genero(tipo_api, tipo, genero))
    for cands in await asyncio.gather(*peticiones):
        fusionar(res, cands)
    return [c for c in res.values() if vale(c, nota_minima=7.0, votos_minimos=1200)]


async def _anime_descubrir(tmdb) -> list[Candidato]:
    res: dict[tuple[TipoObra, int], Candidato] = {}
    for tipo_api, tipo, votos in (("tv", TipoObra.SERIE, 100), ("movie", TipoObra.PELICULA, 200)):
        try:
            datos = await tmdb.descubrir(
                tipo_api, with_genres=16, with_original_language="ja",
                **{"sort_by": "vote_average.desc", "vote_count.gte": votos, "vote_average.gte": 7.0})
        except Exception as e:  # noqa: BLE001
            log.warning("recomendaciones: discover anime %s: %s", tipo_api, e)
            continue
        fusionar(res, [_candidato(i, tipo, "Anime muy bien valorado") for i in datos.get("results", [])])
    return list(res.values())


async def _anime_anilist(cat: Catalogo, semillas: list[DatosObra]) -> list[Candidato]:
    """Recomendaciones de AniList para su anime, resueltas a TMDB por
    título exacto y con la marca de anime confirmada. Es un extra: si
    AniList falla o no resuelve, la estantería se llena con TMDB."""
    anilist = dependencias.cliente_anilist()
    res: dict[tuple[TipoObra, int], Candidato] = {}
    for semilla in [s for s in semillas if s.anilist_id][:3]:
        try:
            medias = await anilist.recomendaciones(semilla.anilist_id)
        except Exception as e:  # noqa: BLE001
            log.warning("recomendaciones: AniList %s: %s", semilla.titulo, e)
            continue
        for media in medias[:12]:
            if (media.get("meanScore") or 0) < 70:
                continue
            titulos = media.get("title") or {}
            buscados = [t for t in (titulos.get("english"), titulos.get("romaji")) if t]
            if not buscados:
                continue
            anio = (media.get("startDate") or {}).get("year")
            try:
                encontrados = await cat.buscar(buscados[0], semilla.tipo, anio, limite=5)
            except Exception:  # noqa: BLE001
                continue
            claves = {normalizar(t) for t in buscados}
            for e in encontrados:
                if e.anime and (normalizar(e.titulo_original) in claves or normalizar(e.titulo) in claves):
                    c = Candidato(item=e, motivo=f"Porque tienes {semilla.titulo} · vía AniList")
                    fusionar(res, [c])
                    break
    return list(res.values())


async def generar_recomendaciones(s: AsyncSession, cat: Catalogo) -> dict:
    """Calcula perfil y estanterías y los guarda en sistema.ajuste.
    Devuelve un resumen con los conteos por sección."""
    tmdb = cat.tmdb
    datos, excluidos, nombres, por_id, indice = await _datos_biblioteca(s, tmdb)
    vistas_claves, vistas_titulos = await _vistas_plex(s)
    perfil = construir_perfil(datos, vistas_claves)
    perfil.nombres_generos = nombres
    perfil.vistas_recientes = vistas_titulos

    def filtrar(cands: list[Candidato], validar: bool = True) -> list[Candidato]:
        """Fuera lo que ya es suyo: por id (salvo la serie a medias, que se
        queda como parcial completable) y por título (misma edición
        resuelta fuera; otra edición se queda con su distintivo)."""
        res: list[Candidato] = []
        for c in cands:
            if validar and not vale(c):
                continue
            obra = por_id.get(c.clave)
            if obra is not None:
                if (obra.tipo == TipoObra.SERIE and obra.estado == "parcial"
                        and obra.faltan_emitidos > 0):
                    _anotar_parcial(c.item, obra, su_id=True)
                    res.append(c)
                continue
            obra = _cruce_titulo(c.item, indice)
            if obra is not None:
                accion = accion_cruce(c.item, obra)
                if accion == "excluir":
                    continue
                if accion == "parcial":
                    _anotar_parcial(c.item, obra, su_id=False)
                else:
                    c.item.otra_edicion_anio = obra.anio
            res.append(c)
        return res

    brutas: list[tuple[str, str, list[Candidato]]] = []
    if perfil.semillas_series:
        principal = perfil.semillas_series[0]
        brutas.append(("rec_porque", f"Porque tienes {principal.titulo}",
                       ordenar(filtrar(await _afines(tmdb, principal)), perfil)[:12]))
        brutas.append(("rec_series", "Series en tu línea",
                       ordenar(filtrar(await _de_semillas(tmdb, perfil.semillas_series[1:7] or perfil.semillas_series[:1])),
                               perfil)[:LIMITE_SECCION]))
    if perfil.semillas_anime or perfil.anime_series:
        anime: dict[tuple[TipoObra, int], Candidato] = {}
        fusionar(anime, filtrar(await _de_semillas(tmdb, perfil.semillas_anime[:5])))
        fusionar(anime, filtrar(await _anime_descubrir(tmdb)))
        fusionar(anime, filtrar(await _anime_anilist(cat, perfil.semillas_anime), validar=False))
        brutas.append(("rec_anime", "Anime en tu línea",
                       ordenar(list(anime.values()), perfil, series_primero=True)[:LIMITE_SECCION]))
    brutas.append(("rec_super", "Superproducciones que te encajan",
                   ordenar(filtrar(await _superproducciones(tmdb, perfil)), perfil,
                           series_primero=True)[:LIMITE_SECCION]))
    if perfil.semillas_peliculas:
        brutas.append(("rec_peliculas", "Películas en tu línea",
                       ordenar(filtrar(await _de_semillas(tmdb, perfil.semillas_peliculas[:6])),
                               perfil)[:LIMITE_SECCION]))

    secciones = [
        {"id": sid, "titulo": titulo, "fija": True,
         "items": [c.item.model_dump(mode="json") for c in cands]}
        for sid, titulo, cands in sin_repetir(brutas) if cands
    ]
    instantanea = {
        "generado_en": datetime.now(UTC).isoformat(),
        "perfil": perfil_a_json(perfil),
        "secciones": secciones,
    }
    fila = await s.get(Ajuste, CLAVE_AJUSTE)
    if fila is None:
        s.add(Ajuste(clave=CLAVE_AJUSTE, valor=instantanea))
    else:
        fila.valor = instantanea
    return {"obras": perfil.total, "secciones": {sec["id"]: len(sec["items"]) for sec in secciones}}
