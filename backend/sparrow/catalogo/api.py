"""Router /api/v1/catalogo (ámbito lectura; el mapa de temporadas, admin).
Ver docs/CATALOGO.md. Formas pactadas con la GUI (web/src/lib/api/tipos.ts)."""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Literal

from fastapi import APIRouter, Body, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow import ajustes_app
from sparrow.auth.deps import Actor, requiere
from sparrow.db import get_sesion
from sparrow.errores import ErrorApi, no_encontrado
from sparrow.jobs import encolar
from sparrow.models import catalogo as m

from .dependencias import cliente_tmdb, cliente_tvmaze
from .estado import estados
from .modelos import Alias, GrupoEpisodios, IdsExternos, Pagina, ResultadoBusqueda, Temporada, TipoObra
from .numeracion import MapaTemporadas
from .parser import ReleaseInfo, parsear_release
from .recomendaciones import CLAVE_AJUSTE as CLAVE_RECOMENDACIONES
from .recomendaciones import aplicar_cruces
from .repositorio import RepositorioAliasPG
from .servicio import LISTADOS, Catalogo
from .tmdb import NoEncontrado
from .trabajos import calcular_mapa
from .vista import (
    EpisodioFicha, TemporadaFicha, agrupar, episodios_bd, episodios_tmdb, numerar, puede_tener_mapa, temporadas_tmdb,
)

log = logging.getLogger(__name__)
router = APIRouter(prefix="/catalogo", tags=["catalogo"])

NOVEDADES = [
    ("tendencias", "Tendencias de la semana"),
    ("cines", "En cines en España"),
    ("series_en_emision", "Series en emisión"),
    ("proximamente", "Próximamente"),
    ("peliculas_populares", "Películas populares"),
    ("series_populares", "Series populares"),
]


class ProximoEpisodio(BaseModel):
    """Próximo episodio por emitir, según la parrilla de TVmaze."""
    fecha: date | None = None
    temporada: int | None = None
    numero: int | None = None
    titulo: str | None = None


class Ficha(ResultadoBusqueda):
    resumen: str | None = None
    proximo_episodio: ProximoEpisodio | None = None
    generos: list[str] = Field(default_factory=list)
    duracion_min: int | None = None
    fecha_estreno: date | None = None
    en_emision: bool = False
    estado_tmdb: str | None = None
    idioma_original: str | None = None
    temporadas: list[TemporadaFicha] = Field(default_factory=list)
    peticion_id: int | None = None
    ids: IdsExternos = Field(default_factory=IdsExternos)
    alias: list[Alias] = Field(default_factory=list)
    grupos_episodios: list[GrupoEpisodios] = Field(default_factory=list)


class Seccion(BaseModel):
    id: str
    titulo: str
    items: list[ResultadoBusqueda]
    fija: bool = False  # sin paginación «Ver más» (recomendaciones calculadas)


class MapaTexto(BaseModel):
    texto: str = Field(description="Una línea por temporada oficial: «1: 1-24», «2: 25-48», «3: 49-»")


async def get_catalogo(s: AsyncSession = Depends(get_sesion)) -> Catalogo:
    return Catalogo(cliente_tmdb(), RepositorioAliasPG(s))


async def _con_estado(s: AsyncSession, items: list[ResultadoBusqueda]) -> list[ResultadoBusqueda]:
    est = await estados(s, ((i.tipo, i.tmdb_id) for i in items))
    for i in items:
        if e := est.get((i.tipo, i.tmdb_id)):
            i.obra_id, i.estado, i.en_biblioteca = e.obra_id, e.estado, True
            i.en_emision, i.faltan_emitidos, i.proximo_episodio_fecha = (
                e.en_emision, e.faltan_emitidos, e.proximo_episodio)
    return items


@router.get("/buscar")
async def buscar(
    q: str = Query(min_length=1, max_length=200),
    tipo: TipoObra | None = None,
    anio: int | None = Query(None, ge=1880, le=2100),
    limite: int = Query(20, ge=1, le=50),
    actor: Actor = Depends(requiere("lectura")),
    s: AsyncSession = Depends(get_sesion),
    cat: Catalogo = Depends(get_catalogo),
) -> dict:
    """Búsqueda en español: título es-ES, original, alternativos y biblioteca.
    Acepta el año y «temporada N» dentro del texto."""
    items = await _con_estado(s, await cat.buscar(q, tipo, anio, limite))
    return {"items": items, "total": len(items), "limite": limite, "desplazamiento": 0}


@router.get("/novedades", response_model=list[Seccion])
async def novedades(
    actor: Actor = Depends(requiere("lectura")),
    s: AsyncSession = Depends(get_sesion),
    cat: Catalogo = Depends(get_catalogo),
):
    async def items_de(clave: str) -> list[ResultadoBusqueda] | None:
        """Dos páginas de la sección; None si TMDB falla en las dos."""
        if clave == "tendencias":
            paginas = await asyncio.gather(cat.tendencias(pagina=1), cat.tendencias(pagina=2),
                                           return_exceptions=True)
        else:
            paginas = await asyncio.gather(cat.listado(clave, 1), cat.listado(clave, 2),
                                           return_exceptions=True)
        buenas = [p for p in paginas if not isinstance(p, Exception)]
        if not buenas:
            return None  # una sección caída no tumba la portada
        return [i for p in buenas for i in p.items]

    brutos = await asyncio.gather(*(items_de(clave) for clave, _ in NOVEDADES))
    # Deduplicado entre secciones: una obra no ocupa hueco en dos carruseles.
    vistos: set[tuple[TipoObra, int]] = set()
    secciones = []
    for (clave, titulo), items in zip(NOVEDADES, brutos):
        if items is None:
            continue
        unicos: list[ResultadoBusqueda] = []
        for i in items:
            k = (i.tipo, i.tmdb_id)
            if k in vistos:
                continue
            vistos.add(k)
            unicos.append(i)
            if len(unicos) >= 20:
                break
        secciones.append(Seccion(id=clave, titulo=titulo, items=await _con_estado(s, unicos)))
    return secciones


class RespuestaRecomendaciones(BaseModel):
    generado_en: str | None = None
    perfil: dict | None = None
    secciones: list[Seccion] = Field(default_factory=list)


@router.get("/recomendaciones", response_model=RespuestaRecomendaciones)
async def recomendaciones(
    actor: Actor = Depends(requiere("lectura")),
    s: AsyncSession = Depends(get_sesion),
):
    """Estanterías personalizadas de la portada, calculadas por el trabajo
    semanal `catalogo.recomendaciones` desde la propia biblioteca. El
    estado se refresca al leer: lo que ya tienes completo sale de la
    lista, lo parcial se queda como completable y otra edición de algo
    tuyo se queda con el aviso de la que tienes (cruce por id y, para las
    ediciones con otro id de TMDB, también por título)."""
    valor = await ajustes_app.leer(s, CLAVE_RECOMENDACIONES)
    if not valor:
        return RespuestaRecomendaciones()
    secciones = []
    for sec in valor.get("secciones", []):
        items = [ResultadoBusqueda.model_validate(i) for i in sec.get("items", [])]
        items = await _con_estado(s, items)
        items = await aplicar_cruces(s, items)
        items = [i for i in items if i.estado not in ("disponible", "vigilado")]
        if items:
            secciones.append(Seccion(id=sec["id"], titulo=sec["titulo"], items=items, fija=True))
    return RespuestaRecomendaciones(
        generado_en=valor.get("generado_en"), perfil=valor.get("perfil"), secciones=secciones)


@router.post("/recomendaciones/refrescar", status_code=202)
async def refrescar_recomendaciones(
    actor: Actor = Depends(requiere("admin")),
    s: AsyncSession = Depends(get_sesion),
):
    """Encola el cálculo de recomendaciones sin esperar al ciclo semanal."""
    await encolar(s, "catalogo.recomendaciones", {}, clave_unica="recomendaciones:manual", commit=False)
    await s.commit()
    return {"encolado": True}


@router.get("/tendencias", response_model=Pagina)
async def tendencias(
    tipo: TipoObra | None = None,
    ventana: Literal["day", "week"] = "week",
    pagina: int = Query(1, ge=1, le=500),
    actor: Actor = Depends(requiere("lectura")),
    s: AsyncSession = Depends(get_sesion),
    cat: Catalogo = Depends(get_catalogo),
):
    p = await cat.tendencias(tipo, ventana, pagina)
    p.items = await _con_estado(s, p.items)
    return p


@router.get("/listados", response_model=list[str])
async def listados(actor: Actor = Depends(requiere("lectura"))):
    return list(LISTADOS)


@router.get("/listados/{clave}", response_model=Pagina)
async def listado(
    clave: str,
    pagina: int = Query(1, ge=1, le=500),
    actor: Actor = Depends(requiere("lectura")),
    s: AsyncSession = Depends(get_sesion),
    cat: Catalogo = Depends(get_catalogo),
):
    if clave not in LISTADOS:
        raise no_encontrado("listado")
    p = await cat.listado(clave, pagina)
    p.items = await _con_estado(s, p.items)
    return p


@router.get("/parsear", response_model=ReleaseInfo)
async def parsear(nombre: str = Query(min_length=1, max_length=500), actor: Actor = Depends(requiere("lectura"))):
    """Depuración: cómo entiende Sparrow un nombre de release."""
    return parsear_release(nombre)


@router.get("/obras/{obra_id}/mapa-temporadas")
async def ver_mapa(obra_id: int, actor: Actor = Depends(requiere("lectura")), s: AsyncSession = Depends(get_sesion)):
    fila = await s.get(m.Obra, obra_id)
    if fila is None:
        raise no_encontrado("obra")
    mapa = MapaTemporadas.model_validate(fila.mapa_temporadas) if fila.mapa_temporadas else None
    return {"mapa": mapa, "texto": mapa.a_texto() if mapa else ""}


@router.put("/obras/{obra_id}/mapa-temporadas")
async def poner_mapa(
    obra_id: int, cuerpo: MapaTexto = Body(...),
    actor: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion),
):
    """Mapa manual (gana a TVDB y a TMDB). Texto vacío lo borra y se recalcula
    en la próxima actualización de la obra."""
    fila = await s.get(m.Obra, obra_id)
    if fila is None:
        raise no_encontrado("obra")
    if not cuerpo.texto.strip():
        fila.mapa_temporadas = None
        await s.commit()
        return {"mapa": None, "texto": ""}
    try:
        mapa = MapaTemporadas.desde_texto(cuerpo.texto)
    except ValueError as e:
        raise ErrorApi(422, str(e), "validacion") from e
    fila.mapa_temporadas = mapa.model_dump()
    await s.commit()
    return {"mapa": mapa, "texto": mapa.a_texto()}


async def _fila(s: AsyncSession, tipo: TipoObra, tmdb_id: int) -> m.Obra | None:
    return (await s.execute(select(m.Obra).where(m.Obra.tipo == tipo.value, m.Obra.tmdb_id == tmdb_id))).scalar_one_or_none()


async def vista_serie(s: AsyncSession, cat: Catalogo, obra: Obra, fila: m.Obra | None
                      ) -> list[EpisodioFicha] | None:
    """Episodios numerados como se muestran (oficiales si hay mapa). None = sin mapa posible
    y fuera de la biblioteca: las temporadas son las de TMDB y los episodios se piden por temporada."""
    eps = await episodios_bd(s, fila.id) if fila is not None else []
    mapa: MapaTemporadas | None = None
    if fila is not None and fila.mapa_temporadas:
        mapa = MapaTemporadas.model_validate(fila.mapa_temporadas)
    elif puede_tener_mapa(obra):
        # Fuera de la biblioteca, o importada sin mapa: se calcula al vuelo (TMDB va cacheado).
        temps = await temporadas_tmdb(cat, obra)
        try:
            mapa = await calcular_mapa(cat, obra, temps)
        except Exception as e:  # noqa: BLE001 - la ficha sale igual, con temporadas TMDB
            log.warning("mapa de temporadas %s: %s", obra.tmdb_id, e)
        if fila is not None and mapa is not None:
            fila.mapa_temporadas = mapa.model_dump()
            await s.commit()
        if not eps:
            eps = episodios_tmdb(temps)
    if not eps:
        return None
    return numerar(eps, mapa)


@router.get("/serie/{tmdb_id}/episodios", response_model=list[EpisodioFicha])
async def episodios(
    tmdb_id: int, temporada: int = Query(ge=0),
    actor: Actor = Depends(requiere("lectura")),
    s: AsyncSession = Depends(get_sesion),
    cat: Catalogo = Depends(get_catalogo),
):
    """Episodios de una temporada tal como sale en la ficha (oficial si hay mapa)."""
    try:
        obra = await cat.obra(TipoObra.SERIE, tmdb_id)
    except NoEncontrado as e:
        raise no_encontrado("serie en TMDB") from e
    eps = await vista_serie(s, cat, obra, await _fila(s, TipoObra.SERIE, tmdb_id))
    if eps is None:
        try:
            eps = numerar(episodios_tmdb([await cat.temporada(tmdb_id, temporada)]), None)
        except NoEncontrado as e:
            raise no_encontrado("temporada") from e
    return [e for e in eps if e.temporada == temporada]


@router.get("/serie/{tmdb_id}/temporada/{numero}", response_model=Temporada)
async def temporada(
    tmdb_id: int, numero: int,
    actor: Actor = Depends(requiere("lectura")),
    cat: Catalogo = Depends(get_catalogo),
):
    try:
        return await cat.temporada(tmdb_id, numero)
    except NoEncontrado as e:
        raise no_encontrado("temporada") from e


@router.get("/{tipo}/{tmdb_id}", response_model=Ficha)
async def ficha(
    tipo: TipoObra, tmdb_id: int,
    actor: Actor = Depends(requiere("lectura")),
    s: AsyncSession = Depends(get_sesion),
    cat: Catalogo = Depends(get_catalogo),
):
    try:
        obra = await cat.obra(tipo, tmdb_id)
    except NoEncontrado as e:
        raise no_encontrado("obra en TMDB") from e
    est = (await estados(s, [(tipo, tmdb_id)])).get((tipo, tmdb_id))
    datos = obra.model_dump(exclude={"temporadas", "sinopsis", "fecha", "estado"})
    f = Ficha(
        **datos, resumen=obra.sinopsis, fecha_estreno=obra.fecha, estado_tmdb=obra.estado,
        en_emision=obra.estado in ("Returning Series", "In Production"),
    )
    if tipo == TipoObra.SERIE:
        # Emisión según TVmaze (sin clave): es un extra de la ficha; si
        # TVmaze no conoce la serie o falla, la ficha sale sin él.
        try:
            prox = await cliente_tvmaze().proximo_episodio(tvdb=obra.ids.tvdb, imdb=obra.ids.imdb)
            if prox:
                f.proximo_episodio = ProximoEpisodio(**prox)
        except Exception as e:  # noqa: BLE001
            log.warning("TVmaze %s: %s", tmdb_id, e)
        eps = await vista_serie(s, cat, obra, await _fila(s, tipo, tmdb_id))
        if eps is not None:
            hay_mapa = any(e.temporada != e.tmdb_temporada or e.numero != e.tmdb_numero for e in eps)
            nombres = None if hay_mapa else {t.numero: t.nombre for t in obra.temporadas}
            f.temporadas = agrupar(eps, nombres)
        else:
            base = est.estado if est else "no_disponible"
            f.temporadas = [TemporadaFicha(numero=t.numero, nombre=t.nombre, episodios=t.num_episodios,
                                           fecha_emision=t.fecha_emision, estado=base, tmdb_temporadas=[t.numero])
                            for t in obra.temporadas]
    if est:
        f.obra_id, f.estado, f.peticion_id, f.en_biblioteca = est.obra_id, est.estado, est.peticion_id, True
        f.faltan_emitidos, f.proximo_episodio_fecha = est.faltan_emitidos, est.proximo_episodio
    return f
