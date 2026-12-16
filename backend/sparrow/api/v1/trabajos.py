from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow.auth.deps import Actor, requiere
from sparrow.db import get_sesion
from sparrow.errores import ErrorApi, no_encontrado
from sparrow.jobs import encolar, registro
from sparrow.models import Trabajo
from sparrow.schemas.comun import Pagina, Paginacion
from sparrow.schemas.sistema import TiposTrabajo, TrabajoCrear, TrabajoOut

router = APIRouter(prefix="/trabajos", tags=["trabajos"])


@router.get("", response_model=Pagina[TrabajoOut])
async def listar(
    estado: str | None = None,
    tipo: str | None = None,
    pag: Paginacion = Depends(),
    _: Actor = Depends(requiere("lectura")),
    s: AsyncSession = Depends(get_sesion),
):
    filtro = []
    if estado:
        filtro.append(Trabajo.estado == estado)
    if tipo:
        filtro.append(Trabajo.tipo == tipo)
    total = (await s.execute(select(func.count()).select_from(Trabajo).where(*filtro))).scalar_one()
    items = (
        await s.execute(select(Trabajo).where(*filtro).order_by(Trabajo.id.desc()).limit(pag.limite).offset(pag.desplazamiento))
    ).scalars().all()
    return Pagina(items=[TrabajoOut.model_validate(t) for t in items], total=total, limite=pag.limite, desplazamiento=pag.desplazamiento)


@router.get("/tipos", response_model=TiposTrabajo)
async def tipos(_: Actor = Depends(requiere("lectura"))):
    return TiposTrabajo(tipos=registro.tipos(), periodicos=registro.periodicos())


@router.post("", response_model=TrabajoOut, status_code=202)
async def crear(datos: TrabajoCrear, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    if registro.info(datos.tipo) is None:
        raise ErrorApi(422, f"tipo de trabajo no registrado: {datos.tipo}", "validacion")
    tid = await encolar(s, datos.tipo, datos.payload, programado_para=datos.programado_para, prioridad=datos.prioridad)
    return await s.get(Trabajo, tid)


async def _cargar(s: AsyncSession, tid: int) -> Trabajo:
    t = await s.get(Trabajo, tid)
    if t is None:
        raise no_encontrado("trabajo")
    return t


@router.get("/{tid}", response_model=TrabajoOut)
async def obtener(tid: int, _: Actor = Depends(requiere("lectura")), s: AsyncSession = Depends(get_sesion)):
    return await _cargar(s, tid)


@router.post("/{tid}/reintentar", response_model=TrabajoOut, status_code=202)
async def reintentar(tid: int, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    t = await _cargar(s, tid)
    if t.estado not in ("fallido", "cancelado", "hecho"):
        raise ErrorApi(409, f"no se puede reintentar un trabajo {t.estado}")
    nuevo = await encolar(s, t.tipo, t.payload, clave_unica=t.clave_unica, prioridad=t.prioridad, max_intentos=t.max_intentos)
    return await s.get(Trabajo, nuevo)


@router.post("/{tid}/cancelar", response_model=TrabajoOut)
async def cancelar(tid: int, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    t = await _cargar(s, tid)
    if t.estado not in ("pendiente", "en_curso"):
        raise ErrorApi(409, f"no se puede cancelar un trabajo {t.estado}")
    t.estado = "cancelado"
    t.terminado = func.now()
    await s.commit()
    await s.refresh(t)
    return t
