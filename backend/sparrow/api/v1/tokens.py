from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow.auth import seguridad as seg
from sparrow.auth.deps import Actor, actor_actual
from sparrow.db import get_sesion
from sparrow.errores import ErrorApi, no_encontrado
from sparrow.models import Token
from sparrow.schemas.acceso import TokenCrear, TokenCreado, TokenOut
from sparrow.schemas.comun import Pagina, Paginacion

router = APIRouter(prefix="/tokens", tags=["tokens"])


@router.get("", response_model=Pagina[TokenOut])
async def listar(
    todos: bool = Query(False, description="Solo admin: tokens de todos los usuarios"),
    pag: Paginacion = Depends(),
    actor: Actor = Depends(actor_actual),
    s: AsyncSession = Depends(get_sesion),
):
    filtro = []
    if not (todos and actor.es_admin):
        filtro.append(Token.usuario_id == actor.usuario.id)
    total = (await s.execute(select(func.count()).select_from(Token).where(*filtro))).scalar_one()
    items = (
        await s.execute(select(Token).where(*filtro).order_by(Token.id.desc()).limit(pag.limite).offset(pag.desplazamiento))
    ).scalars().all()
    return Pagina(items=[TokenOut.model_validate(t) for t in items], total=total, limite=pag.limite, desplazamiento=pag.desplazamiento)


@router.post("", response_model=TokenCreado, status_code=201)
async def crear(datos: TokenCrear, actor: Actor = Depends(actor_actual), s: AsyncSession = Depends(get_sesion)):
    if actor.via == "token" and not actor.es_admin:
        raise ErrorApi(403, "solo una sesión o un token admin pueden crear tokens")
    tope = seg.AMBITO_POR_ROL[actor.usuario.rol]
    if not seg.ambito_cubre(tope, datos.ambito) or not actor.puede(datos.ambito):
        raise ErrorApi(403, f"no puedes crear un token con ámbito '{datos.ambito}'")
    caduca = datos.caduca_en
    if caduca is not None:
        if caduca.tzinfo is None:
            caduca = caduca.replace(tzinfo=UTC)
        if caduca <= datetime.now(UTC):
            raise ErrorApi(422, "la caducidad debe ser futura", "validacion")
    claro, prefijo, hash_ = seg.nuevo_token_api()
    t = Token(usuario_id=actor.usuario.id, nombre=datos.nombre, prefijo=prefijo, secreto_hash=hash_, ambito=datos.ambito, caduca=caduca)
    s.add(t)
    await s.commit()
    await s.refresh(t)
    return TokenCreado(**TokenOut.model_validate(t).model_dump(), token=claro)


@router.delete("/{tid}", status_code=204)
async def revocar(tid: int, actor: Actor = Depends(actor_actual), s: AsyncSession = Depends(get_sesion)):
    t = await s.get(Token, tid)
    if t is None or (t.usuario_id != actor.usuario.id and not actor.es_admin):
        raise no_encontrado("token")
    t.revocado = True
    await s.commit()
    return Response(status_code=204)
