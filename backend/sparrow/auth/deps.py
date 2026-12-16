from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import Depends, Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow.auth import seguridad as seg
from sparrow.config import ajustes
from sparrow.db import get_sesion
from sparrow.errores import ErrorApi
from sparrow.models import Sesion, Token, Usuario

COOKIE = "sparrow_sesion"
COOKIE_ANTIGUA = "ecoarr_sesion"  # sesiones abiertas con el nombre anterior
CABECERA_CSRF = "x-requested-with"
VALOR_CSRF = "sparrow"
VALORES_CSRF = {VALOR_CSRF, "ecoarr"}
METODOS_SEGUROS = {"GET", "HEAD", "OPTIONS"}
# No se actualiza ultimo_uso en cada petición, solo si pasó este tiempo.
REFRESCO = timedelta(minutes=5)


@dataclass
class Actor:
    usuario: Usuario
    ambito: str
    via: str  # "sesion" | "token"
    sesion_id: int | None = None
    token_id: int | None = None

    @property
    def es_admin(self) -> bool:
        return self.ambito == "admin"

    def puede(self, ambito: str) -> bool:
        return seg.ambito_cubre(self.ambito, ambito)


def _ahora() -> datetime:
    return datetime.now(UTC)


async def _por_token(s: AsyncSession, valor: str) -> Actor | None:
    partes = seg.partir_token_api(valor)
    if not partes:
        return None
    prefijo, secreto = partes
    tok = (await s.execute(select(Token).where(Token.prefijo == prefijo))).scalar_one_or_none()
    if tok is None or tok.revocado or not seg.comparar_hash(tok.secreto_hash, seg.sha256(secreto)):
        return None
    ahora = _ahora()
    if tok.caduca is not None and tok.caduca <= ahora:
        return None
    if not tok.usuario.activo:
        return None
    if tok.ultimo_uso is None or ahora - tok.ultimo_uso > REFRESCO:
        await s.execute(update(Token).where(Token.id == tok.id).values(ultimo_uso=ahora))
        await s.commit()
    return Actor(tok.usuario, seg.recortar(tok.ambito, tok.usuario.rol), "token", token_id=tok.id)


async def _por_cookie(s: AsyncSession, valor: str) -> Actor | None:
    ses = (
        await s.execute(select(Sesion).where(Sesion.token_hash == seg.sha256(valor)))
    ).scalar_one_or_none()
    ahora = _ahora()
    if ses is None or ses.caduca <= ahora or not ses.usuario.activo:
        return None
    if ahora - ses.ultimo_uso > REFRESCO:
        await s.execute(
            update(Sesion)
            .where(Sesion.id == ses.id)
            .values(ultimo_uso=ahora, caduca=ahora + timedelta(days=ajustes().sesion_dias))
        )
        await s.commit()
    return Actor(ses.usuario, seg.AMBITO_POR_ROL[ses.usuario.rol], "sesion", sesion_id=ses.id)


async def actor_opcional(request: Request, s: AsyncSession = Depends(get_sesion)) -> Actor | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        actor = await _por_token(s, auth[7:].strip())
        if actor is None:
            raise ErrorApi(401, "token inválido, caducado o revocado", cabeceras={"WWW-Authenticate": "Bearer"})
        return actor
    cookie = request.cookies.get(COOKIE) or request.cookies.get(COOKIE_ANTIGUA)
    if cookie:
        actor = await _por_cookie(s, cookie)
        if actor is not None:
            if request.method not in METODOS_SEGUROS and request.headers.get(CABECERA_CSRF) not in VALORES_CSRF:
                raise ErrorApi(403, f"falta la cabecera X-Requested-With: {VALOR_CSRF}", "csrf")
            return actor
    return None


async def actor_actual(actor: Actor | None = Depends(actor_opcional)) -> Actor:
    if actor is None:
        raise ErrorApi(401, "no autenticado", cabeceras={"WWW-Authenticate": "Bearer"})
    return actor


def requiere(ambito: str):
    if ambito not in seg.JERARQUIA:
        raise ValueError(f"ámbito desconocido: {ambito}")

    async def _dep(actor: Actor = Depends(actor_actual)) -> Actor:
        if not actor.puede(ambito):
            raise ErrorApi(403, f"se necesita ámbito '{ambito}'")
        return actor

    return _dep
