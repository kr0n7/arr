"""Clientes torrent (Transmission, qBittorrent): alta, baja, edición y prueba, como los indexadores."""
from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ecoarr import secretos
from ecoarr.auth.deps import Actor, requiere
from ecoarr.db import get_sesion
from ecoarr.descargas import clientes
from ecoarr.descargas.transmission import ErrorTransmission
from ecoarr.errores import ErrorApi, no_encontrado
from ecoarr.models import ClienteDescarga
from ecoarr.schemas.clientes import ClienteCrear, ClienteEditar, ClienteOut, PruebaCliente

router = APIRouter(prefix="/clientes-descarga", tags=["clientes de descarga"])


def _out(c: ClienteDescarga, preferido_id: int | None = None) -> ClienteOut:
    o = ClienteOut.model_validate(c)
    o.secreto_presente = bool(c.secreto_ref) and secretos.existe(c.secreto_ref)
    o.preferido = c.id == preferido_id
    return o


async def _cargar(s: AsyncSession, cid: int) -> ClienteDescarga:
    c = await s.get(ClienteDescarga, cid)
    if c is None:
        raise no_encontrado("cliente de descarga")
    return c


async def _pref(s: AsyncSession) -> int | None:
    p = await clientes.preferido(s)
    return p.id if p else None


@router.get("/tipos")
async def tipos(_: Actor = Depends(requiere("lectura"))):
    return [{"tipo": k, "nombre": v["nombre"], "url": v["url"], "secreto_ref": k,
             "secreto_presente": secretos.existe(k)} for k, v in clientes.TIPOS.items()]


@router.get("", response_model=list[ClienteOut])
async def listar(_: Actor = Depends(requiere("lectura")), s: AsyncSession = Depends(get_sesion)):
    pref = await _pref(s)
    filas = (await s.execute(select(ClienteDescarga).order_by(ClienteDescarga.prioridad, ClienteDescarga.id))).scalars()
    return [_out(c, pref) for c in filas]


async def _guardar(s: AsyncSession, c: ClienteDescarga) -> ClienteOut:
    try:
        await s.commit()
    except IntegrityError:
        raise ErrorApi(409, "ya existe un cliente con ese nombre") from None
    await s.refresh(c)
    return _out(c, await _pref(s))


@router.post("", response_model=ClienteOut, status_code=201)
async def crear(datos: ClienteCrear, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    c = ClienteDescarga(**datos.model_dump(mode="json"))
    s.add(c)
    return await _guardar(s, c)


@router.get("/{cid}", response_model=ClienteOut)
async def obtener(cid: int, _: Actor = Depends(requiere("lectura")), s: AsyncSession = Depends(get_sesion)):
    return _out(await _cargar(s, cid), await _pref(s))


@router.patch("/{cid}", response_model=ClienteOut)
async def editar(cid: int, datos: ClienteEditar, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    c = await _cargar(s, cid)
    for k, v in datos.model_dump(exclude_unset=True, mode="json").items():
        setattr(c, k, v)
    return await _guardar(s, c)


@router.delete("/{cid}", status_code=204)
async def borrar(cid: int, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    """Las descargas en curso de este cliente pasan a seguirse en el preferido."""
    await s.delete(await _cargar(s, cid))
    await s.commit()
    return Response(status_code=204)


@router.post("/{cid}/probar", response_model=PruebaCliente)
async def probar(cid: int, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    cli = clientes.construir(await _cargar(s, cid))
    try:
        return PruebaCliente(ok=True, version=await cli.version())
    except (ErrorTransmission, OSError) as e:
        return PruebaCliente(ok=False, error=str(e) or type(e).__name__)
    except Exception as e:  # httpx y similares: se informa, no se rompe la GUI
        return PruebaCliente(ok=False, error=f"{type(e).__name__}: {e}")
    finally:
        await cli.cerrar()
