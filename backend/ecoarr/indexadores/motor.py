"""Buscar → decidir → enviar a Transmission, para una obra (y temporada).

Gasto de presupuesto mínimo:
- HD-Olimpo: 1 consulta por tmdbId (+ temporada).
- Indexadores por texto: título es-ES, luego original/alias (máx. `max_variantes`),
  y se para en cuanto una variante trae releases de la obra.
- Una temporada se busca una vez y de esos resultados se eligen pack o episodios.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ecoarr import ajustes_app, eventos
from ecoarr.config import ajustes
from ecoarr.catalogo import emparejar, parsear_release
from ecoarr.catalogo.emparejar import consultas_texto
from ecoarr.decision.seleccion import Evaluacion, Objetivo, PerfilDecision, elegir, evaluar, info_desde
from ecoarr.descargas.transmission import ETIQUETA, Transmission
from ecoarr.models import Descarga, Episodio, Fichero, Indexador, Obra, Perfil, Release, Temporada
from ecoarr.secretos import secreto

from . import servicio
from .base import Adaptador, ErrorIndexador
from .gobernador import PresupuestoAgotado
from .hdolimpo import CATEGORIAS as CAT_HDO
from .huella import HuellaIncompleta
from .modelos import Consulta, Origen, ReleaseIndexador
from .numeracion_obra import Numeracion, numeracion_de

log = logging.getLogger(__name__)
ACTIVAS = ("encolada", "descargando", "sembrando", "importada")


# ---------- vistas ----------
@dataclass
class _Alias:
    titulo: str
    normalizado: str
    origen: str
    pais: str | None = None


@dataclass
class ObraVista:
    """ObraLike para ecoarr.catalogo.emparejar a partir de la fila ORM."""

    tipo: str
    titulo: str
    titulo_original: str
    anio: int | None
    alias: list = field(default_factory=list)


def vista_obra(o: Obra) -> ObraVista:
    return ObraVista(
        tipo=o.tipo, titulo=o.titulo, titulo_original=o.titulo_original or o.titulo, anio=o.anio,
        alias=[_Alias(a.titulo, a.titulo_normalizado, a.origen) for a in (o.alias or [])],
    )


def perfil_decision(p: Perfil | None, tipo: str) -> PerfilDecision:
    defecto_mb = 100 if tipo == "pelicula" else 130
    if p is None:
        return PerfilDecision(max_mb_minuto=defecto_mb)
    return PerfilDecision(
        calidades=list(p.calidades or ["any"]) or ["any"],
        max_mb_minuto=p.max_mb_minuto or defecto_mb,
        idioma_requerido=p.idioma_requerido,
        preferir_castellano=p.preferir_castellano,
    )


def categorias(idx: Indexador, ad: Adaptador, tipo: str) -> list[str]:
    propias = (idx.ajustes or {}).get("categorias", {})
    if tipo in propias:
        return [str(c) for c in propias[tipo]]
    if idx.tipo == "hdolimpo":
        return [CAT_HDO["peliculas" if tipo == "pelicula" else "series"]]
    p = getattr(ad, "p", None)
    return list(p.categorias.por_tipo.get(tipo, [])) if p else []


def transmission() -> Transmission:
    cfg = ajustes()
    return Transmission(_opcional("transmission.url") or cfg.transmission_url,
                        _opcional("transmission.usuario") or cfg.transmission_usuario,
                        _opcional("transmission.password"), transporte=servicio.TRANSPORTE)


async def categoria_descarga(s: AsyncSession, tipo: str) -> tuple[str, str | None]:
    """(carpeta, etiqueta de categoría) para una obra de `tipo`, como Radarr/Sonarr hoy."""
    cat = (await ajustes_app.leer(s, "descargas.categorias") or {}).get(tipo) or {}
    return cat.get("carpeta") or await ajustes_app.leer(s, "descargas.carpeta"), cat.get("etiqueta")


def _opcional(clave: str) -> str | None:
    try:
        return str(secreto(clave))
    except KeyError:
        return None


# ---------- búsqueda ----------
@dataclass
class Resultado:
    indexador: Indexador
    release: ReleaseIndexador


class Buscador:
    """Mantiene los adaptadores abiertos durante un trabajo (búsqueda + grab)."""

    def __init__(self, s: AsyncSession, origen: Origen) -> None:
        self.s = s
        self.origen = origen
        self._adaptadores: dict[int, Adaptador] = {}
        self.agotados: list[PresupuestoAgotado] = []
        self.errores: list[str] = []

    async def adaptador(self, idx: Indexador) -> Adaptador:
        if idx.id not in self._adaptadores:
            self._adaptadores[idx.id] = await servicio.adaptador(self.s, idx)
        return self._adaptadores[idx.id]

    async def cerrar(self) -> None:
        for ad in self._adaptadores.values():
            await ad.cliente.cerrar()

    async def buscar(self, obra: Obra, temporada: int | None) -> list[Resultado]:
        vista = vista_obra(obra)
        ids = obra.ids_externos or {}
        salida: list[Resultado] = []
        for idx in await servicio.activos(self.s):
            try:
                ad = await self.adaptador(idx)
                cats = categorias(idx, ad, obra.tipo)
                if ad.admite_ids:
                    consultas = [Consulta(
                        tmdb_id=obra.tmdb_id, imdb_id=ids.get("imdb"), temporada=temporada,
                        categorias=cats, origen=self.origen,
                    )]
                else:
                    textos = consultas_texto(vista, max_variantes=int((idx.ajustes or {}).get("max_variantes", 2)))
                    consultas = [Consulta(texto=t, categorias=cats, origen=self.origen) for t in textos]
                for c in consultas:
                    res = await ad.buscar(c)
                    salida += [Resultado(idx, r) for r in res]
                    if any(emparejar(parsear_release(r.titulo), vista).coincide for r in res):
                        break
            except PresupuestoAgotado as e:
                self.agotados.append(e)
            except (ErrorIndexador, HuellaIncompleta, httpx.HTTPError, KeyError, ValueError) as e:
                self.errores.append(f"{idx.nombre}: {e}")
                eventos.registrar(self.s, "indexador_error", f"{idx.nombre}: {e}", nivel="aviso", obra_id=obra.id)
        return salida


# ---------- decisión ----------
def evaluar_todos(resultados: list[Resultado], obra: Obra, objetivo: Objetivo,
                  perfil: PerfilDecision, num: Numeracion | None = None) -> list[tuple[Resultado, Evaluacion, dict]]:
    """Con `num`, la temporada y los episodios del release se pasan a numeración TMDB antes de
    decidir («S03E06» de la boticaria = TMDB S01E54), y el parseo guardado va en TMDB."""
    vista = vista_obra(obra)
    out = []
    for r in resultados:
        original = parsear_release(r.release.titulo)
        emp = emparejar(original, vista)
        info = num.a_tmdb(original) if num is not None else original
        ev = evaluar(r.release, info_desde(info), emp.puntuacion if emp.coincide else 0.0, objetivo, perfil)
        if not emp.coincide and ev.rechazo and ev.rechazo.startswith("no coincide"):
            ev.rechazo = f"no coincide con la obra ({getattr(emp, 'motivo', '') or 'título'})"
        parseo = info.model_dump()
        if info is not original:
            parseo["_oficial"] = {"temporadas": original.temporadas, "episodios": original.episodios,
                                  "absoluto": original.episodio_absoluto}
        out.append((r, ev, parseo))
    return out


async def guardar_releases(s: AsyncSession, obra: Obra, evaluados, episodio_id: int | None = None) -> dict[int, Release]:
    filas: dict[int, Release] = {}
    for r, ev, parseo in evaluados:
        if r.release.seed_minimo_segundos:
            parseo = {**parseo, "_seed_minimo": r.release.seed_minimo_segundos}
        fila = Release(
            indexador_id=r.indexador.id, obra_id=obra.id, episodio_id=episodio_id,
            titulo=r.release.titulo, guid=r.release.enlace_detalles or r.release.enlace_descarga,
            url_descarga=r.release.enlace_descarga, tamano=r.release.tamano, seeders=r.release.seeders,
            publicado=r.release.fecha, parseo=parseo, puntuacion=int(ev.puntuacion), rechazo=ev.rechazo,
        )
        s.add(fila)
        filas[id(ev)] = fila
    await s.flush()
    return filas


async def grab(s: AsyncSession, buscador: Buscador, r: Resultado, obra: Obra,
               release_fila: Release | None, episodio_id: int | None) -> Descarga | None:
    ad = await buscador.adaptador(r.indexador)
    d = await ad.descargar(r.release, buscador.origen)
    carpeta, categoria = await categoria_descarga(s, obra.tipo)
    etiquetas = [ETIQUETA] + ([categoria] if categoria else [])
    tr = transmission()
    try:
        h, _dup = await tr.anadir(torrent=d.torrent, magnet=d.magnet, carpeta=carpeta, etiquetas=etiquetas)
    finally:
        await tr.cerrar()
    existente = (await s.execute(select(Descarga).where(Descarga.hash == h))).scalar_one_or_none()
    if existente:
        return existente
    # torrent-duplicate: ya estaba en Transmission (de Javi o del stack anterior). Se sigue para
    # saber cuándo está, pero es ajeno: nunca se quita ni se borran sus datos.
    fila = Descarga(
        hash=h, obra_id=obra.id, episodio_id=episodio_id, indexador_id=r.indexador.id,
        release_id=release_fila.id if release_fila else None, nombre=r.release.titulo,
        estado="encolada", carpeta=None if _dup else carpeta, tamano=r.release.tamano,
        etiqueta=None if _dup else ETIQUETA, propia=not _dup,
    )
    s.add(fila)
    await s.flush()
    eventos.registrar(s, "descarga_ajena" if _dup else "descarga_enviada",
                      f"{'Ya estaba en Transmission (no se quitará)' if _dup else 'Enviado a Transmission'}: "
                      f"{r.release.titulo}", obra_id=obra.id, indexador=r.indexador.nombre, hash=h)
    return fila


async def episodios_pendientes(s: AsyncSession, obra: Obra, temporada: int) -> list[Episodio]:
    hoy = date.today()
    q = (
        select(Episodio).join(Temporada, Episodio.temporada_id == Temporada.id)
        .where(Episodio.obra_id == obra.id, Temporada.numero == temporada, Episodio.vigilado.is_(True))
        .order_by(Episodio.numero)
    )
    eps = [e for e in (await s.execute(q)).scalars().all() if e.fecha_emision is None or e.fecha_emision <= hoy]
    if not eps:
        return []
    ids = [e.id for e in eps]
    con_fichero = set((await s.execute(select(Fichero.episodio_id).where(Fichero.episodio_id.in_(ids)))).scalars())
    en_curso = set((await s.execute(
        select(Descarga.episodio_id).where(Descarga.episodio_id.in_(ids), Descarga.estado.in_(ACTIVAS))
    )).scalars())
    return [e for e in eps if e.id not in con_fichero | en_curso]


async def episodios_en_packs(s: AsyncSession, obra: Obra) -> set[tuple[int, int]]:
    """Episodios TMDB que cubre algún pack activo (parseo ya en TMDB si la serie tiene mapa)."""
    filas = (await s.execute(
        select(Release.parseo).join(Descarga, Descarga.release_id == Release.id)
        .where(Descarga.obra_id == obra.id, Descarga.episodio_id.is_(None), Descarga.estado.in_(ACTIVAS))
    )).scalars().all()
    res: set[tuple[int, int]] = set()
    for p in filas:
        p = p or {}
        if "_oficial" in p:
            res |= {(t, e) for t in p.get("temporadas", []) for e in p.get("episodios", [])}
    return res


async def temporada_en_curso(s: AsyncSession, obra: Obra, temporada: int) -> bool:
    """¿Hay ya un pack de esa temporada descargándose?"""
    filas = (await s.execute(
        select(Release.parseo).join(Descarga, Descarga.release_id == Release.id)
        .where(Descarga.obra_id == obra.id, Descarga.episodio_id.is_(None), Descarga.estado.in_(ACTIVAS))
    )).scalars().all()
    return any(temporada in (p or {}).get("temporadas", []) for p in filas)


async def procesar_obra(s: AsyncSession, obra: Obra, temporadas: list[int] | None,
                        origen: Origen, episodios: set[tuple[int, int]] | None = None) -> dict:
    """`episodios` (temporada, número TMDB) limita las temporadas que aparecen en él a esos
    episodios; las demás de `temporadas` van completas. Devuelve {"enviadas": n, "sin_resultado": [...], "agotados": [...]}."""
    perfil = perfil_decision(await s.get(Perfil, obra.perfil_id) if obra.perfil_id else None, obra.tipo)
    duraciones = await ajustes_app.leer(s, "decision.duracion_defecto_min")
    buscador = Buscador(s, origen)
    enviadas, sin_resultado = 0, []
    try:
        if obra.tipo == "pelicula":
            ya = (await s.execute(select(Fichero.id).where(Fichero.obra_id == obra.id).limit(1))).first()
            activa = (await s.execute(select(Descarga.id).where(
                Descarga.obra_id == obra.id, Descarga.estado.in_(ACTIVAS)).limit(1))).first()
            if ya or activa:
                return {"enviadas": 0, "sin_resultado": [], "agotados": [], "errores": [],
                        "libre_desde": None, "nota": "ya en biblioteca o en curso"}
            obj = Objetivo("pelicula", anio=obra.anio, duracion_minutos=duraciones.get("pelicula"))
            res = await buscador.buscar(obra, None)
            evs = evaluar_todos(res, obra, obj, perfil)
            filas = await guardar_releases(s, obra, evs)
            mejor = elegir([ev for _, ev, _ in evs])
            if mejor:
                r = next(r for r, ev, _ in evs if ev is mejor)
                if await grab(s, buscador, r, obra, filas.get(id(mejor)), None):
                    enviadas += 1
            else:
                sin_resultado.append("pelicula")
        else:
            if not temporadas:
                temporadas = sorted(set((await s.execute(
                    select(Temporada.numero).where(Temporada.obra_id == obra.id, Temporada.numero > 0,
                                                   Temporada.vigilada.is_(True))
                )).scalars()))
            num = await numeracion_de(s, obra)
            en_packs = await episodios_en_packs(s, obra) if num.con_mapa else set()
            for t in temporadas:
                pendientes = await episodios_pendientes(s, obra, t)
                if episodios and any(tt == t for tt, _ in episodios):  # temporada pedida a episodios
                    pendientes = [e for e in pendientes if (t, e.numero) in episodios]
                if num.con_mapa:
                    # La temporada TMDB puede ser varias oficiales (boticaria: T1 TMDB = T1-T3):
                    # se busca y se decide por temporada oficial, que es como publican los trackers.
                    pendientes = [e for e in pendientes if (t, e.numero) not in en_packs]
                    grupos: dict[int, list[Episodio]] = {}
                    for e in pendientes:
                        grupos.setdefault(num.oficial(t, e.numero)[0], []).append(e)
                    total_oficial: dict[int, int] = {}
                    for tt, ee in num.absolutos:
                        if tt == t:
                            o = num.oficial(tt, ee)[0]
                            total_oficial[o] = total_oficial.get(o, 0) + 1
                    tandas = [(o, eps, len(eps) == total_oficial.get(o, -1)) for o, eps in sorted(grupos.items())]
                elif not pendientes or await temporada_en_curso(s, obra, t):
                    continue
                else:
                    total_eps = len((await s.execute(
                        select(Episodio.id).join(Temporada, Episodio.temporada_id == Temporada.id)
                        .where(Episodio.obra_id == obra.id, Temporada.numero == t)
                    )).all())
                    tandas = [(t, pendientes, len(pendientes) == total_eps)]
                for consulta, eps, completa in tandas:
                    res = await buscador.buscar(obra, consulta)
                    # 1) pack si no hay nada de esa temporada todavía
                    if completa:
                        obj = Objetivo("serie", temporada=t,
                                       episodios=[e.numero for e in eps] if num.con_mapa else [],
                                       duracion_minutos=duraciones.get("episodio", 45) * max(1, len(eps)))
                        evs = evaluar_todos(res, obra, obj, perfil, num)
                        filas = await guardar_releases(s, obra, evs)
                        mejor = elegir([ev for _, ev, _ in evs if ev.info.es_pack or not ev.info.episodios])
                        if mejor:
                            r = next(r for r, ev, _ in evs if ev is mejor)
                            if await grab(s, buscador, r, obra, filas.get(id(mejor)), None):
                                enviadas += 1
                                continue
                    # 2) episodio a episodio con los mismos resultados (sin consultas nuevas)
                    for ep in eps:
                        obj = Objetivo("serie", temporada=t, episodios=[ep.numero],
                                       duracion_minutos=duraciones.get("episodio", 45))
                        evs = [x for x in evaluar_todos(res, obra, obj, perfil, num) if not x[1].info.es_pack]
                        mejor = elegir([ev for _, ev, _ in evs])
                        if not mejor:
                            ot, oe = num.oficial(t, ep.numero)
                            sin_resultado.append(f"S{ot:02d}E{oe:02d}")
                            continue
                        r, ev, parseo = next(x for x in evs if x[1] is mejor)
                        filas = await guardar_releases(s, obra, [(r, ev, parseo)], ep.id)
                        if await grab(s, buscador, r, obra, filas.get(id(ev)), ep.id):
                            enviadas += 1
    finally:
        await buscador.cerrar()
    return {
        "enviadas": enviadas,
        "sin_resultado": sin_resultado,
        "agotados": [e.motivo for e in buscador.agotados],
        "errores": buscador.errores,
        "libre_desde": min((e.libre_desde for e in buscador.agotados), default=None),
    }
