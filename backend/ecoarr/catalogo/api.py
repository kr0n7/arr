"""Router /api/v1/catalogo (ámbito lectura). Ver docs/CATALOGO.md."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ecoarr.auth.deps import Actor, requiere
from ecoarr.db import get_sesion

from .dependencias import cliente_tmdb
from .modelos import Obra, Pagina, ResultadoBusqueda, Temporada, TipoObra
from .parser import ReleaseInfo, parsear_release
from .repositorio import RepositorioAliasPG
from .servicio import LISTADOS, Catalogo
from .tmdb import NoEncontrado

router = APIRouter(prefix="/catalogo", tags=["catalogo"])


async def get_catalogo(s: AsyncSession = Depends(get_sesion)) -> Catalogo:
    return Catalogo(cliente_tmdb(), RepositorioAliasPG(s))


def _404(e: NoEncontrado) -> HTTPException:
    return HTTPException(404, detail="No está en TMDB")


@router.get("/buscar")
async def buscar(
    q: str = Query(min_length=1, max_length=200),
    tipo: TipoObra | None = None,
    anio: int | None = Query(None, ge=1880, le=2100),
    limite: int = Query(20, ge=1, le=50),
    actor: Actor = Depends(requiere("lectura")),
    cat: Catalogo = Depends(get_catalogo),
) -> dict:
    """Búsqueda en español: título es-ES, original, alternativos y biblioteca.
    Acepta el año y «temporada N» dentro del texto."""
    items: list[ResultadoBusqueda] = await cat.buscar(q, tipo, anio, limite)
    return {"items": items, "total": len(items), "limite": limite, "desplazamiento": 0}


@router.get("/tendencias", response_model=Pagina)
async def tendencias(
    tipo: TipoObra | None = None,
    ventana: Literal["day", "week"] = "week",
    pagina: int = Query(1, ge=1, le=500),
    actor: Actor = Depends(requiere("lectura")),
    cat: Catalogo = Depends(get_catalogo),
):
    return await cat.tendencias(tipo, ventana, pagina)


@router.get("/listados", response_model=list[str])
async def listados(actor: Actor = Depends(requiere("lectura"))):
    return list(LISTADOS)


@router.get("/listados/{clave}", response_model=Pagina)
async def listado(
    clave: str,
    pagina: int = Query(1, ge=1, le=500),
    actor: Actor = Depends(requiere("lectura")),
    cat: Catalogo = Depends(get_catalogo),
):
    if clave not in LISTADOS:
        raise HTTPException(404, detail=f"Listado desconocido: {clave}")
    return await cat.listado(clave, pagina)


@router.get("/{tipo}/{tmdb_id}", response_model=Obra)
async def ficha(
    tipo: TipoObra, tmdb_id: int,
    actor: Actor = Depends(requiere("lectura")),
    cat: Catalogo = Depends(get_catalogo),
):
    try:
        return await cat.obra(tipo, tmdb_id)
    except NoEncontrado as e:
        raise _404(e) from e


@router.get("/serie/{tmdb_id}/temporada/{numero}", response_model=Temporada)
async def temporada(
    tmdb_id: int, numero: int,
    actor: Actor = Depends(requiere("lectura")),
    cat: Catalogo = Depends(get_catalogo),
):
    try:
        return await cat.temporada(tmdb_id, numero)
    except NoEncontrado as e:
        raise _404(e) from e


@router.get("/parsear", response_model=ReleaseInfo)
async def parsear(nombre: str = Query(min_length=1, max_length=500), actor: Actor = Depends(requiere("lectura"))):
    """Depuración: cómo entiende Eco ARR un nombre de release."""
    return parsear_release(nombre)
