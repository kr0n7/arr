"""Gobernador de peticiones a indexadores.

Todo acceso de red a un tracker pasa por `reservar()`. Aplica los presupuestos del indexador
(ventana deslizante de consultas y grabs + intervalo mínimo) y el presupuesto global, serializando
con advisory locks de PostgreSQL para que varios procesos no se pasen del límite.
"""
import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from sparrow.models import Ajuste, Indexador, Llamada, Presupuesto
from sparrow.models.indexadores import ORIGENES_LLAMADA, TIPOS_CONSULTA, TIPOS_LLAMADA

LOCK_CLASE = 4242
LOCK_GLOBAL = 0
AJUSTE_PAUSA = "indexadores.pausa_global"
AJUSTE_GLOBAL = "indexadores.presupuesto_global"

PRESUPUESTO_DEFECTO: dict[str, list[dict]] = {
    "automatismo": [{"ventana_segundos": 86400, "max_consultas": 300, "max_grabs": 10, "intervalo_min_segundos": 2}],
    "usuario": [{"ventana_segundos": 86400, "max_consultas": 60, "max_grabs": 5, "intervalo_min_segundos": 20}],
    "identificado": [{"ventana_segundos": 86400, "max_consultas": 30, "max_grabs": 5, "intervalo_min_segundos": 30}],
}


class PresupuestoAgotado(Exception):
    def __init__(self, indexador_id: int | None, libre_desde: datetime, motivo: str):
        super().__init__(motivo)
        self.indexador_id = indexador_id
        self.libre_desde = libre_desde
        self.motivo = motivo


@dataclass
class LlamadaEnCurso:
    id: int
    indexador_id: int
    tipo: str
    codigo_http: int | None = None
    detalle: str | None = None
    resultado: str | None = None  # para forzar "bloqueado" (p. ej. 403 del tracker)


@dataclass
class _Limite:
    ventana_segundos: int
    max_consultas: int | None
    max_grabs: int | None
    intervalo_min_segundos: int


def _ahora() -> datetime:
    return datetime.now(UTC)


def _grupo(tipo: str) -> tuple[str, ...]:
    return TIPOS_CONSULTA if tipo in TIPOS_CONSULTA else ("grab",)


async def _libre_por_ventana(
    s: AsyncSession, indexador_id: int | None, tipos: tuple[str, ...], lim: _Limite, maximo: int, ahora: datetime
) -> datetime | None:
    """Si el cupo está lleno, devuelve cuándo se libera una plaza; si no, None."""
    desde = ahora - timedelta(seconds=lim.ventana_segundos)
    filtro = [Llamada.fecha > desde, Llamada.tipo.in_(tipos)]
    if indexador_id is not None:
        filtro.append(Llamada.indexador_id == indexador_id)
    if maximo <= 0:
        return ahora + timedelta(seconds=lim.ventana_segundos)
    fecha = (
        await s.execute(
            select(Llamada.fecha).where(*filtro).order_by(Llamada.fecha.desc()).offset(maximo - 1).limit(1)
        )
    ).scalar_one_or_none()
    return None if fecha is None else fecha + timedelta(seconds=lim.ventana_segundos)


async def _ultima(s: AsyncSession, indexador_id: int | None) -> datetime | None:
    q = select(func.max(Llamada.fecha))
    if indexador_id is not None:
        q = q.where(Llamada.indexador_id == indexador_id)
    return (await s.execute(q)).scalar_one_or_none()


async def _evaluar(
    s: AsyncSession, indexador_id: int | None, limites: list[_Limite], tipo: str, ahora: datetime
) -> tuple[datetime | None, float, str]:
    """Devuelve (libre_desde si agotado, segundos de espera por intervalo, motivo)."""
    tipos = _grupo(tipo)
    ambito = f"indexador {indexador_id}" if indexador_id is not None else "global"
    libre: datetime | None = None
    motivo = ""
    espera = 0.0
    ultima = None
    for lim in limites:
        maximo = lim.max_grabs if tipos == ("grab",) else lim.max_consultas
        if maximo is not None:
            l = await _libre_por_ventana(s, indexador_id, tipos, lim, maximo, ahora)
            if l is not None and (libre is None or l > libre):
                libre = l
                motivo = f"{ambito}: {maximo} {'grabs' if tipos == ('grab',) else 'consultas'} por {lim.ventana_segundos}s"
        if lim.intervalo_min_segundos:
            if ultima is None:
                ultima = await _ultima(s, indexador_id)
            if ultima is not None:
                falta = (ultima + timedelta(seconds=lim.intervalo_min_segundos) - ahora).total_seconds()
                espera = max(espera, falta)
    return libre, espera, motivo


async def _limites_globales(s: AsyncSession) -> tuple[bool, list[_Limite]]:
    filas = dict((await s.execute(select(Ajuste.clave, Ajuste.valor).where(Ajuste.clave.in_((AJUSTE_PAUSA, AJUSTE_GLOBAL))))).all())
    pausa = bool(filas.get(AJUSTE_PAUSA))
    g = filas.get(AJUSTE_GLOBAL)
    limites = []
    if isinstance(g, dict):
        limites.append(
            _Limite(
                int(g.get("ventana_segundos", 86400)), g.get("max_consultas"), g.get("max_grabs"),
                int(g.get("intervalo_min_segundos", 0)),
            )
        )
    return pausa, limites


async def _intentar(
    fab: async_sessionmaker[AsyncSession], indexador_id: int, tipo: str, origen: str, detalle: str | None
) -> tuple[int | None, float, PresupuestoAgotado | None]:
    """Una tentativa: (id de llamada registrada | None, espera en s, error de presupuesto | None)."""
    async with fab() as s, s.begin():
        pausa, globales = await _limites_globales(s)
        ahora = _ahora()
        if pausa:
            return None, 0, PresupuestoAgotado(indexador_id, ahora + timedelta(minutes=15), "pausa global activa")
        if globales:
            await s.execute(text("SELECT pg_advisory_xact_lock(:c, :o)"), {"c": LOCK_CLASE, "o": LOCK_GLOBAL})
        await s.execute(text("SELECT pg_advisory_xact_lock(:c, :o)"), {"c": LOCK_CLASE, "o": indexador_id})
        idx = await s.get(Indexador, indexador_id)
        if idx is None:
            raise LookupError(f"indexador {indexador_id} no existe")
        if not idx.activo:
            return None, 0, PresupuestoAgotado(indexador_id, ahora + timedelta(hours=1), f"indexador {idx.nombre} inactivo")
        presup = (await s.execute(select(Presupuesto).where(Presupuesto.indexador_id == indexador_id))).scalars().all()
        limites = [_Limite(p.ventana_segundos, p.max_consultas, p.max_grabs, p.intervalo_min_segundos) for p in presup]
        ahora = _ahora()
        libre, espera, motivo = await _evaluar(s, indexador_id, limites, tipo, ahora)
        if globales:
            libre_g, espera_g, motivo_g = await _evaluar(s, None, globales, tipo, ahora)
            if libre_g is not None and (libre is None or libre_g > libre):
                libre, motivo = libre_g, motivo_g
            espera = max(espera, espera_g)
        if libre is not None:
            return None, 0, PresupuestoAgotado(indexador_id, libre, f"presupuesto agotado ({motivo})")
        if espera > 0:
            return None, espera, None
        llamada = Llamada(indexador_id=indexador_id, tipo=tipo, origen=origen, fecha=ahora, resultado="pendiente", detalle=detalle)
        s.add(llamada)
        await s.flush()
        return llamada.id, 0, None


@asynccontextmanager
async def reservar(
    sesion: AsyncSession,
    indexador_id: int,
    tipo: str = "consulta",
    origen: str = "busqueda",
    *,
    espera_max: float = 60,
    detalle: str | None = None,
) -> AsyncIterator[LlamadaEnCurso]:
    """Reserva una llamada al indexador. Usa su propia sesión: no hace commit de la tuya."""
    if tipo not in TIPOS_LLAMADA:
        raise ValueError(f"tipo de llamada inválido: {tipo}")
    if origen not in ORIGENES_LLAMADA:
        raise ValueError(f"origen de llamada inválido: {origen}")
    fab = async_sessionmaker(sesion.bind, expire_on_commit=False)
    limite_espera = time.monotonic() + espera_max
    while True:
        lid, espera, error = await _intentar(fab, indexador_id, tipo, origen, detalle)
        if error is not None:
            raise error
        if lid is not None:
            break
        if time.monotonic() + espera > limite_espera:
            raise PresupuestoAgotado(indexador_id, _ahora() + timedelta(seconds=espera), "intervalo mínimo")
        await asyncio.sleep(espera)

    llamada = LlamadaEnCurso(lid, indexador_id, tipo)
    t0 = time.monotonic()
    resultado = "ok"
    try:
        yield llamada
    except BaseException as e:
        resultado = "error"
        if llamada.detalle is None:
            llamada.detalle = f"{e.__class__.__name__}: {e}"[:2000]
        raise
    finally:
        async with fab() as s:
            await s.execute(
                update(Llamada)
                .where(Llamada.id == lid)
                .values(
                    resultado=llamada.resultado or resultado,
                    codigo_http=llamada.codigo_http,
                    latencia_ms=int((time.monotonic() - t0) * 1000),
                    detalle=llamada.detalle,
                )
            )
            await s.commit()


async def uso(s: AsyncSession, indexador_id: int) -> list[dict]:
    """Uso actual de cada presupuesto del indexador (para la API)."""
    ahora = _ahora()
    salida = []
    presup = (
        await s.execute(
            select(Presupuesto).where(Presupuesto.indexador_id == indexador_id).order_by(Presupuesto.ventana_segundos)
        )
    ).scalars().all()
    for p in presup:
        desde = ahora - timedelta(seconds=p.ventana_segundos)
        filas = dict(
            (
                await s.execute(
                    select(Llamada.tipo, func.count())
                    .where(Llamada.indexador_id == indexador_id, Llamada.fecha > desde)
                    .group_by(Llamada.tipo)
                )
            ).all()
        )
        consultas = sum(v for k, v in filas.items() if k in TIPOS_CONSULTA)
        grabs = filas.get("grab", 0)
        lim = _Limite(p.ventana_segundos, p.max_consultas, p.max_grabs, p.intervalo_min_segundos)
        libre = None
        for tipos, maximo in ((TIPOS_CONSULTA, p.max_consultas), (("grab",), p.max_grabs)):
            if maximo is not None:
                l = await _libre_por_ventana(s, indexador_id, tipos, lim, maximo, ahora)
                if l is not None and (libre is None or l > libre):
                    libre = l
        salida.append(
            {
                "id": p.id, "ventana_segundos": p.ventana_segundos, "max_consultas": p.max_consultas,
                "max_grabs": p.max_grabs, "intervalo_min_segundos": p.intervalo_min_segundos,
                "usado_consultas": consultas, "usado_grabs": grabs, "libre_desde": libre,
            }
        )
    return salida
