from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ecoarr import eventos
from ecoarr.api.v1.obras import crear_obra
from ecoarr.auth.deps import Actor, requiere
from ecoarr.config import ajustes
from ecoarr.db import get_sesion
from ecoarr.errores import ErrorApi, no_encontrado
from ecoarr.jobs import encolar
from ecoarr.models import Peticion, PeticionTemporada
from ecoarr.models.peticiones import ESTADOS_ACTIVOS
from ecoarr.schemas.comun import Pagina, Paginacion
from ecoarr.schemas.peticiones import EstadoPeticion, PeticionCrear, PeticionOut, Rechazo

router = APIRouter(prefix="/peticiones", tags=["peticiones"])


async def _cargar(s: AsyncSession, pid: int, actor: Actor) -> Peticion:
    p = await s.get(Peticion, pid)
    if p is None or (not actor.es_admin and p.usuario_id != actor.usuario.id):
        raise no_encontrado("petición")
    return p


async def _aprobar(s: AsyncSession, p: Peticion, actor: Actor) -> None:
    p.estado = "aprobada"
    p.aprobada_por = actor.usuario.id
    p.aprobada_en = datetime.now(UTC)
    await encolar(s, "peticiones.procesar", {"peticion_id": p.id}, clave_unica=f"peticion:{p.id}", commit=False)
    eventos.registrar(s, "peticion.aprobada", f"Petición {p.id} aprobada", obra_id=p.obra_id, peticion_id=p.id)


@router.get("", response_model=Pagina[PeticionOut])
async def listar(
    estado: EstadoPeticion | None = None,
    pag: Paginacion = Depends(),
    actor: Actor = Depends(requiere("lectura")),
    s: AsyncSession = Depends(get_sesion),
):
    filtro = []
    if not actor.es_admin:
        filtro.append(Peticion.usuario_id == actor.usuario.id)
    if estado:
        filtro.append(Peticion.estado == estado)
    total = (await s.execute(select(func.count()).select_from(Peticion).where(*filtro))).scalar_one()
    items = (
        await s.execute(
            select(Peticion).where(*filtro).order_by(Peticion.creada.desc()).limit(pag.limite).offset(pag.desplazamiento)
        )
    ).unique().scalars().all()
    return Pagina(items=[PeticionOut.de(p) for p in items], total=total, limite=pag.limite, desplazamiento=pag.desplazamiento)


@router.post("", response_model=PeticionOut, status_code=201)
async def crear(datos: PeticionCrear, actor: Actor = Depends(requiere("peticiones")), s: AsyncSession = Depends(get_sesion)):
    # Serializa por obra para no duplicar peticiones activas.
    await s.execute(select(func.pg_advisory_xact_lock(4245, datos.tmdb_id)))
    obra, _ = await crear_obra(s, datos.tmdb_id, datos.tipo)
    obra.vigilada = True
    activa = (
        await s.execute(select(Peticion.id).where(Peticion.obra_id == obra.id, Peticion.estado.in_(ESTADOS_ACTIVOS)))
    ).first()
    if activa:
        raise ErrorApi(409, f"ya hay una petición activa para esta obra (id {activa[0]})", "peticion_duplicada")
    p = Peticion(obra_id=obra.id, usuario_id=actor.usuario.id, estado="pendiente")
    if datos.tipo == "serie" and datos.temporadas:
        p.temporadas = [PeticionTemporada(numero=n) for n in sorted(set(datos.temporadas))]
    s.add(p)
    await s.flush()
    eventos.registrar(s, "peticion.creada", f"Petición {p.id} de {actor.usuario.usuario}", obra_id=obra.id, peticion_id=p.id)
    if actor.es_admin or ajustes().autoaprobar:
        await _aprobar(s, p, actor)
    await s.commit()
    await s.refresh(p)
    return PeticionOut.de(p)


@router.get("/{pid}", response_model=PeticionOut)
async def obtener(pid: int, actor: Actor = Depends(requiere("lectura")), s: AsyncSession = Depends(get_sesion)):
    return PeticionOut.de(await _cargar(s, pid, actor))


@router.delete("/{pid}", status_code=204)
async def cancelar(pid: int, actor: Actor = Depends(requiere("peticiones")), s: AsyncSession = Depends(get_sesion)):
    p = await _cargar(s, pid, actor)
    if not actor.es_admin and p.estado not in ("pendiente", "aprobada"):
        raise ErrorApi(409, "la petición ya está en marcha; pide a un admin que la cancele")
    eventos.registrar(s, "peticion.cancelada", f"Petición {p.id} cancelada por {actor.usuario.usuario}", obra_id=p.obra_id)
    await s.delete(p)
    await s.commit()
    return Response(status_code=204)


@router.post("/{pid}/aprobar", response_model=PeticionOut)
async def aprobar(pid: int, actor: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    p = await _cargar(s, pid, actor)
    if p.estado not in ("pendiente", "rechazada", "fallida"):
        raise ErrorApi(409, f"no se puede aprobar una petición en estado {p.estado}")
    await _aprobar(s, p, actor)
    await s.commit()
    await s.refresh(p)
    return PeticionOut.de(p)


@router.post("/{pid}/rechazar", response_model=PeticionOut)
async def rechazar(pid: int, datos: Rechazo | None = None, actor: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    p = await _cargar(s, pid, actor)
    if p.estado not in ("pendiente", "aprobada"):
        raise ErrorApi(409, f"no se puede rechazar una petición en estado {p.estado}")
    p.estado = "rechazada"
    p.motivo = datos.motivo if datos else None
    eventos.registrar(s, "peticion.rechazada", f"Petición {p.id} rechazada", obra_id=p.obra_id)
    await s.commit()
    await s.refresh(p)
    return PeticionOut.de(p)
