"""Router /api/v1/catalogo (ámbito lectura; el mapa de temporadas, admin).
Ver docs/CATALOGO.md. Formas pactadas con la GUI (web/src/lib/api/tipos.ts)."""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Literal

from fastapi import APIRouter, Body, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ecoarr.auth.deps import Actor, requiere
from ecoarr.db import get_sesion
from ecoarr.errores import ErrorApi, no_encontrado
from ecoarr.models import catalogo as m

from .dependencias import cliente_tmdb
from .estado import estados
from .modelos import Alias, GrupoEpisodios, IdsExternos, Pagina, ResultadoBusqueda, Temporada, TipoObra
from .numeracion import MapaTemporadas
from .parser import ReleaseInfo, parsear_release
from .repositorio import RepositorioAliasPG
from .servicio import LISTADOS, Catalogo
from .tmdb import NoEncontrado

router = APIRouter(prefix="/catalogo", tags=["catalogo"])

NOVEDADES = [
    ("tendencias", "Tendencias de la semana"),
    ("cines", "En cines en España"),
    ("series_en_emision", "Series en emisión"),
    ("proximamente", "Próximamente"),
    ("peliculas_populares", "Películas populares"),
    ("series_populares", "Series populares"),
]


class TemporadaFicha(BaseModel):
    numero: int
    nombre: str | None = None
    episodios: int = 0
    fecha_emision: date | None = None
    estado: str = "no_disponible"


class Ficha(ResultadoBusqueda):
    resumen: str | None = None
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


class MapaTexto(BaseModel):
    texto: str = Field(description="Una línea por temporada oficial: «1: 1-24», «2: 25-48», «3: 49-»")


async def get_catalogo(s: AsyncSession = Depends(get_sesion)) -> Catalogo:
    return Catalogo(cliente_tmdb(), RepositorioAliasPG(s))


async def _con_estado(s: AsyncSession, items: list[ResultadoBusqueda]) -> list[ResultadoBusqueda]:
    est = await estados(s, ((i.tipo, i.tmdb_id) for i in items))
    for i in items:
        if e := est.get((i.tipo, i.tmdb_id)):
            i.obra_id, i.estado, i.en_biblioteca = e.obra_id, e.estado, True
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
    paginas = await asyncio.gather(
        *(cat.tendencias() if clave == "tendencias" else cat.listado(clave) for clave, _ in NOVEDADES),
        return_exceptions=True)
    secciones = []
    for (clave, titulo), pagina in zip(NOVEDADES, paginas):
        if isinstance(pagina, Exception):
            continue  # una sección caída no tumba la portada
        secciones.append(Seccion(id=clave, titulo=titulo, items=await _con_estado(s, pagina.items)))
    return secciones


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
    """Depuración: cómo entiende Eco ARR un nombre de release."""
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
    est = (await estados(s, [(tipo, tmdb_id)], por_temporada=True)).get((tipo, tmdb_id))
    datos = obra.model_dump(exclude={"temporadas", "sinopsis", "fecha", "estado"})
    f = Ficha(
        **datos, resumen=obra.sinopsis, fecha_estreno=obra.fecha, estado_tmdb=obra.estado,
        en_emision=obra.estado in ("Returning Series", "In Production"),
        temporadas=[TemporadaFicha(numero=t.numero, nombre=t.nombre, episodios=t.num_episodios,
                                   fecha_emision=t.fecha_emision,
                                   estado=(est.por_temporada or {}).get(t.numero, est.estado) if est else "no_disponible")
                    for t in obra.temporadas],
    )
    if est:
        f.obra_id, f.estado, f.peticion_id, f.en_biblioteca = est.obra_id, est.estado, est.peticion_id, True
    return f
