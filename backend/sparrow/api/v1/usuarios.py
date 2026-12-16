from fastapi import APIRouter, Depends, Response
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow.auth import seguridad as seg
from sparrow.auth.deps import Actor, requiere
from sparrow.db import get_sesion
from sparrow.errores import ErrorApi, no_encontrado
from sparrow.models import Sesion, Usuario
from sparrow.schemas.acceso import UsuarioCrear, UsuarioEditar, UsuarioOut
from sparrow.schemas.comun import Pagina, Paginacion

router = APIRouter(prefix="/usuarios", tags=["usuarios"])


async def _admins_activos(s: AsyncSession) -> int:
    return (
        await s.execute(select(func.count()).select_from(Usuario).where(Usuario.rol == "admin", Usuario.activo.is_(True)))
    ).scalar_one()


@router.get("", response_model=Pagina[UsuarioOut])
async def listar(pag: Paginacion = Depends(), _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    total = (await s.execute(select(func.count()).select_from(Usuario))).scalar_one()
    items = (
        await s.execute(select(Usuario).order_by(Usuario.id).limit(pag.limite).offset(pag.desplazamiento))
    ).scalars().all()
    return Pagina(items=[UsuarioOut.model_validate(u) for u in items], total=total, limite=pag.limite, desplazamiento=pag.desplazamiento)


@router.post("", response_model=UsuarioOut, status_code=201)
async def crear(datos: UsuarioCrear, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    u = Usuario(usuario=datos.usuario, password_hash=seg.hash_password(datos.password), rol=datos.rol)
    s.add(u)
    try:
        await s.commit()
    except IntegrityError:
        raise ErrorApi(409, "ese nombre de usuario ya existe") from None
    return u


@router.get("/{uid}", response_model=UsuarioOut)
async def obtener(uid: int, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    u = await s.get(Usuario, uid)
    if u is None:
        raise no_encontrado("usuario")
    return u


@router.patch("/{uid}", response_model=UsuarioOut)
async def editar(uid: int, datos: UsuarioEditar, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    await s.execute(select(func.pg_advisory_xact_lock(4244)))
    u = await s.get(Usuario, uid)
    if u is None:
        raise no_encontrado("usuario")
    pierde_admin = u.rol == "admin" and u.activo and (datos.rol == "usuario" or datos.activo is False)
    if pierde_admin and await _admins_activos(s) <= 1:
        raise ErrorApi(409, "no se puede degradar ni desactivar al último admin", "ultimo_admin")
    if datos.rol is not None:
        u.rol = datos.rol
    if datos.activo is not None:
        u.activo = datos.activo
    if datos.password is not None:
        u.password_hash = seg.hash_password(datos.password)
    if datos.password is not None or datos.activo is False:
        await s.execute(delete(Sesion).where(Sesion.usuario_id == u.id))
    await s.commit()
    await s.refresh(u)
    return u


@router.delete("/{uid}", status_code=204)
async def borrar(uid: int, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    await s.execute(select(func.pg_advisory_xact_lock(4244)))
    u = await s.get(Usuario, uid)
    if u is None:
        raise no_encontrado("usuario")
    if u.rol == "admin" and u.activo and await _admins_activos(s) <= 1:
        raise ErrorApi(409, "no se puede borrar al último admin", "ultimo_admin")
    await s.delete(u)
    await s.commit()
    return Response(status_code=204)
