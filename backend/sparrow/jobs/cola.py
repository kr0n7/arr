"""Cola de trabajos sobre PostgreSQL (FOR UPDATE SKIP LOCKED + NOTIFY)."""
import logging
import traceback
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from sparrow.jobs import registro
from sparrow.models import Trabajo

log = logging.getLogger(__name__)
CANAL = "sparrow_trabajos"
HUERFANO = timedelta(minutes=30)


class ErrorDefinitivo(Exception):
    """El trabajo falla sin reintentos."""


class Reprogramar(Exception):
    """El trabajo vuelve a pendiente para `cuando`, sin gastar intento."""

    def __init__(self, cuando: datetime, motivo: str = ""):
        super().__init__(motivo or f"reprogramado para {cuando.isoformat()}")
        self.cuando = cuando


@dataclass
class Contexto:
    trabajo_id: int
    tipo: str
    intento: int
    _fabrica: async_sessionmaker[AsyncSession] = field(repr=False)

    def sesion(self) -> AbstractAsyncContextManager[AsyncSession]:
        return self._fabrica()


def _ahora() -> datetime:
    return datetime.now(UTC)


async def encolar(
    s: AsyncSession,
    tipo: str,
    payload: dict | None = None,
    *,
    clave_unica: str | None = None,
    programado_para: datetime | None = None,
    prioridad: int | None = None,
    max_intentos: int | None = None,
    commit: bool = True,
) -> int | None:
    """Encola un trabajo. Devuelve su id, o el del ya existente si `clave_unica` coincide con uno activo."""
    d = registro.info(tipo)
    valores: dict[str, Any] = {
        "tipo": tipo,
        "payload": payload or {},
        "clave_unica": clave_unica,
        "prioridad": prioridad if prioridad is not None else (d.prioridad if d else 100),
        "max_intentos": max_intentos if max_intentos is not None else (d.max_intentos if d else 3),
    }
    if programado_para is not None:
        valores["programado_para"] = programado_para
    stmt = insert(Trabajo).values(**valores)
    if clave_unica:
        stmt = stmt.on_conflict_do_nothing(
            index_elements=["clave_unica"],
            index_where=text("estado IN ('pendiente', 'en_curso') AND clave_unica IS NOT NULL"),
        )
    tid = (await s.execute(stmt.returning(Trabajo.id))).scalar_one_or_none()
    if tid is None and clave_unica:
        tid = (
            await s.execute(
                select(Trabajo.id).where(
                    Trabajo.clave_unica == clave_unica, Trabajo.estado.in_(("pendiente", "en_curso"))
                )
            )
        ).scalar_one_or_none()
    await s.execute(text(f"NOTIFY {CANAL}"))
    if commit:
        await s.commit()
    return tid


async def tomar(s: AsyncSession, tipos: list[str]) -> Trabajo | None:
    """Toma el siguiente trabajo pendiente de los tipos dados y lo marca en curso."""
    if not tipos:
        return None
    sub = (
        select(Trabajo.id)
        .where(Trabajo.estado == "pendiente", Trabajo.programado_para <= _ahora(), Trabajo.tipo.in_(tipos))
        .order_by(Trabajo.prioridad, Trabajo.programado_para, Trabajo.id)
        .limit(1)
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    res = await s.execute(
        update(Trabajo)
        .where(Trabajo.id == sub)
        .values(estado="en_curso", iniciado=_ahora(), intentos=Trabajo.intentos + 1, error=None)
        .returning(Trabajo)
    )
    t = res.scalar_one_or_none()
    await s.commit()
    return t


def espera_reintento(intento: int) -> timedelta:
    return timedelta(seconds=30 * 4 ** max(intento - 1, 0))


async def ejecutar(fabrica: async_sessionmaker[AsyncSession], t: Trabajo) -> str:
    """Ejecuta un trabajo ya tomado y guarda el resultado. Devuelve el estado final."""
    from sparrow.indexadores.gobernador import PresupuestoAgotado

    d = registro.info(t.tipo)
    valores: dict[str, Any]
    if d is None:
        valores = {"estado": "fallido", "error": f"tipo de trabajo no registrado: {t.tipo}", "terminado": _ahora()}
    else:
        ctx = Contexto(t.id, t.tipo, t.intentos, fabrica)
        try:
            resultado = await d.funcion(ctx, t.payload or {})
            valores = {"estado": "hecho", "resultado": resultado, "terminado": _ahora()}
        except PresupuestoAgotado as e:
            valores = {
                "estado": "pendiente", "programado_para": e.libre_desde, "error": str(e),
                "intentos": t.intentos - 1, "iniciado": None,
            }
        except Reprogramar as e:
            valores = {
                "estado": "pendiente", "programado_para": e.cuando, "error": str(e),
                "intentos": t.intentos - 1, "iniciado": None,
            }
        except ErrorDefinitivo as e:
            valores = {"estado": "fallido", "error": str(e) or e.__class__.__name__, "terminado": _ahora()}
        except Exception as e:  # noqa: BLE001
            log.exception("trabajo %s (%s) falló", t.id, t.tipo)
            err = f"{e.__class__.__name__}: {e}\n{traceback.format_exc(limit=5)}"
            if t.intentos < t.max_intentos:
                valores = {
                    "estado": "pendiente", "error": err, "iniciado": None,
                    "programado_para": _ahora() + espera_reintento(t.intentos),
                }
            else:
                valores = {"estado": "fallido", "error": err, "terminado": _ahora()}
    async with fabrica() as s:
        # Si lo cancelaron mientras corría, no se pisa.
        await s.execute(update(Trabajo).where(Trabajo.id == t.id, Trabajo.estado == "en_curso").values(**valores))
        await s.commit()
    return valores["estado"]


async def recuperar_huerfanos(s: AsyncSession) -> int:
    res = await s.execute(
        update(Trabajo)
        .where(Trabajo.estado == "en_curso", Trabajo.iniciado < _ahora() - HUERFANO)
        .values(estado="pendiente", iniciado=None, error="recuperado: en curso demasiado tiempo")
    )
    await s.commit()
    return res.rowcount or 0


async def planificar_periodicos(s: AsyncSession) -> None:
    """Asegura un trabajo pendiente por cada tipo periódico (clave_unica = periodico:<tipo>)."""
    for tipo, cada in registro.periodicos().items():
        clave = f"periodico:{tipo}"
        activo = (
            await s.execute(
                select(Trabajo.id).where(Trabajo.clave_unica == clave, Trabajo.estado.in_(("pendiente", "en_curso")))
            )
        ).first()
        if activo:
            continue
        ultimo = (
            await s.execute(
                select(Trabajo.terminado)
                .where(Trabajo.clave_unica == clave, Trabajo.terminado.is_not(None))
                .order_by(Trabajo.terminado.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        cuando = (ultimo + timedelta(seconds=cada)) if ultimo else _ahora()
        await encolar(s, tipo, {}, clave_unica=clave, programado_para=cuando, commit=False)
    await s.commit()
