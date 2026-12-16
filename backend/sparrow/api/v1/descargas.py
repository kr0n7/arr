from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow.auth.deps import Actor, requiere
from sparrow.db import get_sesion
from sparrow.errores import no_encontrado
from sparrow.models import Descarga
from sparrow.schemas.comun import Pagina, Paginacion
from sparrow.schemas.sistema import DescargaOut

router = APIRouter(prefix="/descargas", tags=["descargas"])


@router.get("", response_model=Pagina[DescargaOut])
async def listar(
    estado: str | None = None,
    obra_id: int | None = None,
    pag: Paginacion = Depends(),
    _: Actor = Depends(requiere("lectura")),
    s: AsyncSession = Depends(get_sesion),
):
    filtro = []
    if estado:
        filtro.append(Descarga.estado == estado)
    if obra_id:
        filtro.append(Descarga.obra_id == obra_id)
    total = (await s.execute(select(func.count()).select_from(Descarga).where(*filtro))).scalar_one()
    items = (
        await s.execute(select(Descarga).where(*filtro).order_by(Descarga.creado.desc()).limit(pag.limite).offset(pag.desplazamiento))
    ).scalars().all()
    return Pagina(items=[DescargaOut.model_validate(d) for d in items], total=total, limite=pag.limite, desplazamiento=pag.desplazamiento)


@router.get("/{did}", response_model=DescargaOut)
async def obtener(did: int, _: Actor = Depends(requiere("lectura")), s: AsyncSession = Depends(get_sesion)):
    d = await s.get(Descarga, did)
    if d is None:
        raise no_encontrado("descarga")
    return d


@router.delete("/{did}", status_code=204)
async def borrar(did: int, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    d = await s.get(Descarga, did)
    if d is None:
        raise no_encontrado("descarga")
    await s.delete(d)
    await s.commit()
    return Response(status_code=204)
