import logging

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from sparrow.auth.deps import Actor, requiere
from sparrow.db import get_sesion
from sparrow.errores import ErrorApi, no_encontrado
from sparrow.jobs import encolar
from sparrow.models import Alias, Obra, Temporada
from sparrow.schemas.catalogo import ObraCrear, ObraDetalle, ObraEditar, ObraOut, TemporadaOut, TipoObra
from sparrow.schemas.comun import Pagina, Paginacion
from sparrow.texto import normalizar

log = logging.getLogger(__name__)
router = APIRouter(prefix="/obras", tags=["obras"])


async def _rellenar_ficha(s: AsyncSession, o: Obra) -> None:
    """Título, año, póster y alias desde TMDB al momento, para no depender del worker.
    404 si TMDB no conoce la obra; cualquier otro fallo (sin token, TMDB caído) se deja al
    trabajo catalogo.actualizar_obra, que además trae temporadas y episodios."""
    try:
        from sparrow.catalogo.dependencias import cliente_tmdb
        from sparrow.catalogo.modelos import TipoObra as TipoCatalogo
        from sparrow.catalogo.repositorio import guardar_obra
        from sparrow.catalogo.servicio import AliasEnMemoria, Catalogo
        from sparrow.catalogo.tmdb import NoEncontrado
    except ModuleNotFoundError:
        return
    try:
        ficha = await Catalogo(cliente_tmdb(), AliasEnMemoria()).obra(TipoCatalogo(o.tipo), o.tmdb_id)
    except NoEncontrado:
        raise no_encontrado("obra en TMDB") from None
    except Exception as e:  # noqa: BLE001
        log.warning("ficha TMDB %s/%s al crear la obra: %s", o.tipo, o.tmdb_id, e)
        return
    await guardar_obra(s, o, ficha)
    await s.flush()


async def crear_obra(s: AsyncSession, tmdb_id: int, tipo: str, *, vigilada: bool = True, raiz: str | None = None,
                     perfil_id: int | None = None) -> tuple[Obra, bool]:
    """Devuelve (obra, creada). Si es nueva encola catalogo.actualizar_obra. No hace commit."""
    o = (await s.execute(select(Obra).where(Obra.tmdb_id == tmdb_id, Obra.tipo == tipo))).scalar_one_or_none()
    if o is not None:
        return o, False
    o = Obra(tmdb_id=tmdb_id, tipo=tipo, titulo="", vigilada=vigilada, raiz=raiz, perfil_id=perfil_id, ids_externos={})
    s.add(o)
    await s.flush()
    await _rellenar_ficha(s, o)
    await encolar(s, "catalogo.actualizar_obra", {"obra_id": o.id}, clave_unica=f"obra:{o.id}", commit=False)
    return o, True


@router.get("", response_model=Pagina[ObraOut])
async def listar(
    tipo: TipoObra | None = None,
    vigilada: bool | None = None,
    q: str | None = Query(None, min_length=1),
    pag: Paginacion = Depends(),
    _: Actor = Depends(requiere("lectura")),
    s: AsyncSession = Depends(get_sesion),
):
    filtro = []
    if tipo:
        filtro.append(Obra.tipo == tipo)
    if vigilada is not None:
        filtro.append(Obra.vigilada.is_(vigilada))
    if q:
        n = f"%{normalizar(q)}%"
        filtro.append(
            or_(
                Obra.titulo.ilike(f"%{q}%"),
                exists().where(Alias.obra_id == Obra.id, Alias.titulo_normalizado.like(n)),
            )
        )
    total = (await s.execute(select(func.count()).select_from(Obra).where(*filtro))).scalar_one()
    items = (
        await s.execute(select(Obra).where(*filtro).order_by(Obra.titulo, Obra.id).limit(pag.limite).offset(pag.desplazamiento))
    ).scalars().all()
    return Pagina(items=[ObraOut.model_validate(o) for o in items], total=total, limite=pag.limite, desplazamiento=pag.desplazamiento)


@router.post("", response_model=ObraDetalle, status_code=201)
async def crear(datos: ObraCrear, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    try:
        o, nueva = await crear_obra(s, datos.tmdb_id, datos.tipo, vigilada=datos.vigilada, raiz=datos.raiz, perfil_id=datos.perfil_id)
        if not nueva:
            raise ErrorApi(409, "la obra ya está en la biblioteca")
        await s.commit()
    except IntegrityError:
        raise ErrorApi(409, "la obra ya está en la biblioteca o el perfil no existe") from None
    await s.refresh(o)
    await s.refresh(o, ["alias"])
    return o


@router.get("/{oid}", response_model=ObraDetalle)
async def obtener(oid: int, _: Actor = Depends(requiere("lectura")), s: AsyncSession = Depends(get_sesion)):
    o = await s.get(Obra, oid)
    if o is None:
        raise no_encontrado("obra")
    return o


@router.patch("/{oid}", response_model=ObraDetalle)
async def editar(oid: int, datos: ObraEditar, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    o = await s.get(Obra, oid)
    if o is None:
        raise no_encontrado("obra")
    for k, v in datos.model_dump(exclude_unset=True).items():
        setattr(o, k, v)
    try:
        await s.commit()
    except IntegrityError:
        raise ErrorApi(409, "perfil inexistente") from None
    await s.refresh(o)
    return o


@router.delete("/{oid}", status_code=204)
async def borrar(oid: int, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    o = await s.get(Obra, oid)
    if o is None:
        raise no_encontrado("obra")
    await s.delete(o)
    await s.commit()
    return Response(status_code=204)


@router.get("/{oid}/temporadas", response_model=list[TemporadaOut])
async def temporadas(oid: int, _: Actor = Depends(requiere("lectura")), s: AsyncSession = Depends(get_sesion)):
    if await s.get(Obra, oid) is None:
        raise no_encontrado("obra")
    return (
        await s.execute(
            select(Temporada).where(Temporada.obra_id == oid).order_by(Temporada.numero).options(selectinload(Temporada.episodios))
        )
    ).scalars().all()
