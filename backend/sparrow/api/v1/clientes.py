"""Clientes de descargas: alta, baja, edición y prueba (como los indexadores)."""
from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow import secretos
from sparrow.auth.deps import Actor, requiere
from sparrow.db import get_sesion
from sparrow.descargas import clientes as svc
from sparrow.descargas.cliente import TIPOS, ErrorCliente
from sparrow.errores import ErrorApi, no_encontrado
from sparrow.models import Cliente
from sparrow.schemas.clientes import ClienteCrear, ClienteEditar, ClienteOut, PruebaCliente

router = APIRouter(prefix="/clientes", tags=["clientes"])


def _out(c: Cliente) -> ClienteOut:
    o = ClienteOut.model_validate(c)
    o.secreto_presente = bool(c.secreto_ref) and secretos.existe(c.secreto_ref)
    return o


async def _cargar(s: AsyncSession, cid: int) -> Cliente:
    c = await s.get(Cliente, cid)
    if c is None:
        raise no_encontrado("cliente")
    return c


@router.get("", response_model=list[ClienteOut])
async def listar(_: Actor = Depends(requiere("lectura")), s: AsyncSession = Depends(get_sesion)):
    q = select(Cliente).order_by(Cliente.prioridad, Cliente.id)
    return [_out(c) for c in (await s.execute(q)).scalars()]


@router.get("/tipos")
async def tipos(_: Actor = Depends(requiere("lectura"))):
    return [{"tipo": t.tipo, "nombre": t.nombre, "url_ejemplo": t.url_ejemplo, "claves": t.claves,
             "secreto_ref": t.tipo, "secreto_presente": secretos.existe(t.tipo)} for t in TIPOS.values()]


@router.post("", response_model=ClienteOut, status_code=201)
async def crear(datos: ClienteCrear, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    c = Cliente(**datos.model_dump(exclude={"ajustes"}), ajustes=datos.ajustes.model_dump(exclude_none=True))
    s.add(c)
    try:
        await s.commit()
    except IntegrityError:
        raise ErrorApi(409, "ya existe un cliente con ese nombre") from None
    await s.refresh(c)
    return _out(c)


@router.get("/{cid}", response_model=ClienteOut)
async def obtener(cid: int, _: Actor = Depends(requiere("lectura")), s: AsyncSession = Depends(get_sesion)):
    return _out(await _cargar(s, cid))


@router.patch("/{cid}", response_model=ClienteOut)
async def editar(cid: int, datos: ClienteEditar, _: Actor = Depends(requiere("admin")),
                 s: AsyncSession = Depends(get_sesion)):
    c = await _cargar(s, cid)
    cambios = datos.model_dump(exclude_unset=True, exclude={"ajustes"})
    for k, v in cambios.items():
        setattr(c, k, v)
    if datos.ajustes is not None:
        c.ajustes = datos.ajustes.model_dump(exclude_none=True)
    try:
        await s.commit()
    except IntegrityError:
        raise ErrorApi(409, "ya existe un cliente con ese nombre") from None
    await s.refresh(c)
    return _out(c)


@router.delete("/{cid}", status_code=204)
async def borrar(cid: int, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    await s.delete(await _cargar(s, cid))
    await s.commit()
    return Response(status_code=204)


@router.post("/{cid}/probar", response_model=PruebaCliente)
async def probar(cid: int, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    """Conecta con el cliente y pide su versión (síncrono: unos segundos como mucho)."""
    c = await _cargar(s, cid)
    secretos.cargar(recargar=True)
    cli = svc.abrir(c)
    try:
        return PruebaCliente(ok=True, version=await cli.version())
    except ErrorCliente as e:
        return PruebaCliente(ok=False, detalle=str(e))
    finally:
        await cli.cerrar()
