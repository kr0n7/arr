from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow.auth import seguridad as seg
from sparrow.auth.deps import COOKIE, COOKIE_ANTIGUA, Actor, actor_actual
from sparrow.config import ajustes
from sparrow.db import get_sesion
from sparrow.errores import ErrorApi
from sparrow.models import IntentoLogin, Sesion, Usuario
from sparrow.schemas.acceso import CambioPassword, EstadoAuth, Login, Setup, UsuarioOut, Yo

router = APIRouter(prefix="/auth", tags=["auth"])


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


async def _abrir_sesion(s: AsyncSession, usuario: Usuario, request: Request, response: Response) -> None:
    claro, hash_ = seg.nuevo_token_sesion()
    dias = ajustes().sesion_dias
    s.add(
        Sesion(
            usuario_id=usuario.id,
            token_hash=hash_,
            caduca=datetime.now(UTC) + timedelta(days=dias),
            ip=_ip(request),
            user_agent=(request.headers.get("user-agent") or "")[:512],
        )
    )
    await s.commit()
    response.set_cookie(
        COOKIE, claro, max_age=dias * 86400, httponly=True, samesite="lax",
        secure=ajustes().cookie_secure, path="/",
    )


def _yo(actor_usuario: Usuario, ambito: str, via: str) -> Yo:
    return Yo(usuario=UsuarioOut.model_validate(actor_usuario), ambito=ambito, via=via)


@router.get("/estado", response_model=EstadoAuth)
async def estado(s: AsyncSession = Depends(get_sesion)):
    n = (await s.execute(select(func.count()).select_from(Usuario))).scalar_one()
    return EstadoAuth(configurado=n > 0)


@router.post("/setup", response_model=Yo, status_code=201)
async def setup(datos: Setup, request: Request, response: Response, s: AsyncSession = Depends(get_sesion)):
    # Lock para que dos setups simultáneos no creen dos admins.
    await s.execute(select(func.pg_advisory_xact_lock(4243)))
    n = (await s.execute(select(func.count()).select_from(Usuario))).scalar_one()
    if n > 0:
        raise ErrorApi(409, "ya hay usuarios configurados", "ya_configurado")
    u = Usuario(usuario=datos.usuario, password_hash=seg.hash_password(datos.password), rol="admin")
    s.add(u)
    await s.flush()
    await _abrir_sesion(s, u, request, response)
    return _yo(u, "admin", "sesion")


@router.post("/login", response_model=Yo)
async def login(datos: Login, request: Request, response: Response, s: AsyncSession = Depends(get_sesion)):
    cfg = ajustes()
    ip = _ip(request)
    desde = datetime.now(UTC) - timedelta(minutes=cfg.login_ventana_min)
    fallos = (
        await s.execute(
            select(func.count()).select_from(IntentoLogin).where(
                IntentoLogin.usuario == datos.usuario, IntentoLogin.ip == ip,
                IntentoLogin.ok.is_(False), IntentoLogin.fecha > desde,
            )
        )
    ).scalar_one()
    # Tope adicional por usuario desde cualquier IP (la IP sola se puede rotar).
    fallos_usuario = (
        await s.execute(
            select(func.count()).select_from(IntentoLogin).where(
                IntentoLogin.usuario == datos.usuario, IntentoLogin.ok.is_(False), IntentoLogin.fecha > desde,
            )
        )
    ).scalar_one()
    if fallos >= cfg.login_max_fallos or fallos_usuario >= cfg.login_max_fallos * 4:
        raise ErrorApi(429, "demasiados intentos fallidos; espera unos minutos", cabeceras={"Retry-After": str(cfg.login_ventana_min * 60)})
    u = (await s.execute(select(Usuario).where(Usuario.usuario == datos.usuario))).scalar_one_or_none()
    ok = seg.verificar_password(u.password_hash if u else seg.HASH_FICTICIO, datos.password)
    ok = ok and u is not None and u.activo
    s.add(IntentoLogin(usuario=datos.usuario, ip=ip, ok=ok))
    if not ok:
        await s.commit()
        raise ErrorApi(401, "usuario o contraseña incorrectos", "credenciales")
    assert u is not None
    if seg.necesita_rehash(u.password_hash):
        u.password_hash = seg.hash_password(datos.password)
    await _abrir_sesion(s, u, request, response)
    return _yo(u, seg.AMBITO_POR_ROL[u.rol], "sesion")


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, s: AsyncSession = Depends(get_sesion)):
    cookie = request.cookies.get(COOKIE) or request.cookies.get(COOKIE_ANTIGUA)
    if cookie:
        await s.execute(delete(Sesion).where(Sesion.token_hash == seg.sha256(cookie)))
        await s.commit()
    response.delete_cookie(COOKIE, path="/")
    response.delete_cookie(COOKIE_ANTIGUA, path="/")
    response.status_code = 204
    return response


@router.get("/yo", response_model=Yo)
async def yo(actor: Actor = Depends(actor_actual)):
    return _yo(actor.usuario, actor.ambito, actor.via)


@router.post("/password", status_code=204)
async def cambiar_password(datos: CambioPassword, actor: Actor = Depends(actor_actual), s: AsyncSession = Depends(get_sesion)):
    u = await s.get(Usuario, actor.usuario.id)
    assert u is not None
    if not seg.verificar_password(u.password_hash, datos.actual):
        raise ErrorApi(400, "la contraseña actual no es correcta", "credenciales")
    u.password_hash = seg.hash_password(datos.nueva)
    q = delete(Sesion).where(Sesion.usuario_id == u.id)
    if actor.sesion_id is not None:
        q = q.where(Sesion.id != actor.sesion_id)
    await s.execute(q)
    await s.commit()
    return Response(status_code=204)
