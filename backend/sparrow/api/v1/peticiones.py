import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow import eventos
from sparrow.api.v1.obras import crear_obra
from sparrow.auth.deps import Actor, requiere
from sparrow.catalogo.estado import estados
from sparrow.catalogo.modelos import TipoObra
from sparrow.config import ajustes
from sparrow.db import get_sesion
from sparrow.errores import ErrorApi, no_encontrado
from sparrow.jobs import encolar
from sparrow.models import Episodio, Peticion, PeticionEpisodio, PeticionTemporada, Temporada
from sparrow.models.peticiones import ESTADOS_ACTIVOS
from sparrow.schemas.comun import Pagina, Paginacion
from sparrow.schemas.peticiones import EstadoPeticion, PeticionCrear, PeticionOut, Rechazo

log = logging.getLogger(__name__)
router = APIRouter(prefix="/peticiones", tags=["peticiones"])


async def _cargar(s: AsyncSession, pid: int, actor: Actor) -> Peticion:
    p = await s.get(Peticion, pid)
    if p is None or (not actor.es_admin and p.usuario_id != actor.usuario.id):
        raise no_encontrado("petición")
    return p


async def _con_detalle(s: AsyncSession, salidas: list[PeticionOut]) -> list[PeticionOut]:
    """Rellena el estado en biblioteca (y su detalle) de cada petición, para
    que la lista distinga «Completa» de «En emisión · al día» o «Parcial»."""
    if not salidas:
        return salidas
    est = await estados(s, ((TipoObra(o.obra.tipo), o.obra.tmdb_id) for o in salidas))
    for o in salidas:
        if e := est.get((TipoObra(o.obra.tipo), o.obra.tmdb_id)):
            o.estado_biblioteca = e.estado
            o.en_emision, o.faltan_emitidos, o.proximo_episodio_fecha = (
                e.en_emision, e.faltan_emitidos, e.proximo_episodio)
    return salidas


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
    salidas = await _con_detalle(s, [PeticionOut.de(p) for p in items])
    return Pagina(items=salidas, total=total, limite=pag.limite, desplazamiento=pag.desplazamiento)


@router.post("", response_model=PeticionOut, status_code=201)
async def crear(datos: PeticionCrear, actor: Actor = Depends(requiere("peticiones")), s: AsyncSession = Depends(get_sesion)):
    # Serializa por obra para no duplicar peticiones activas.
    await s.execute(select(func.pg_advisory_xact_lock(4245, datos.tmdb_id)))
    obra, nueva = await crear_obra(s, datos.tmdb_id, datos.tipo)
    obra.vigilada = True
    activa = (
        await s.execute(select(Peticion.id).where(Peticion.obra_id == obra.id, Peticion.estado.in_(ESTADOS_ACTIVOS)))
    ).first()
    if activa:
        raise ErrorApi(409, f"ya hay una petición activa para esta obra (id {activa[0]})", "peticion_duplicada")
    p = Peticion(obra_id=obra.id, usuario_id=actor.usuario.id, estado="pendiente")
    if datos.tipo == "serie" and (datos.temporadas or datos.episodios):
        completas = set(datos.temporadas or [])
        # Episodios sueltos de temporadas que no se piden enteras.
        sueltos = sorted({(e.temporada, e.numero) for e in datos.episodios or [] if e.temporada not in completas})
        p.temporadas = [PeticionTemporada(numero=n) for n in sorted(completas | {t for t, _ in sueltos})]
        p.episodios = [PeticionEpisodio(temporada=t, numero=n) for t, n in sorted(set(sueltos))]
        if nueva:
            await _sincronizar(s, obra)
        await _vigilar(s, obra.id, completas, set(sueltos), solo_esto=nueva)
    s.add(p)
    await s.flush()
    eventos.registrar(s, "peticion.creada", f"Petición {p.id} de {actor.usuario.usuario}", obra_id=obra.id, peticion_id=p.id)
    if actor.es_admin or ajustes().autoaprobar:
        await _aprobar(s, p, actor)
    await s.commit()
    await s.refresh(p)
    return PeticionOut.de(p)


async def _sincronizar(s: AsyncSession, obra) -> None:
    """Temporadas y episodios al momento en una serie nueva, para poder vigilar solo lo pedido.
    Si TMDB falla, lo hará el trabajo catalogo.actualizar_obra (y se vigilará la serie entera)."""
    try:
        from sparrow.catalogo.dependencias import catalogo_global
        from sparrow.catalogo.trabajos import sincronizar_obra
        async with s.begin_nested():
            await sincronizar_obra(s, catalogo_global(), obra)
    except Exception as e:  # noqa: BLE001
        log.warning("temporadas TMDB de la obra %s al pedirla: %s", obra.id, e)


async def _vigilar(s: AsyncSession, obra_id: int, temporadas: set[int], episodios: set[tuple[int, int]],
                   solo_esto: bool = False) -> None:
    """Pedir algo es vigilarlo: el motor solo busca episodios vigilados (los importados de
    Sonarr pueden venir sin vigilar). En una serie nueva (`solo_esto`) se vigila solo lo pedido,
    para que la vigilancia no descargue temporadas que nadie ha pedido."""
    filas = (await s.execute(
        select(Temporada, Episodio).join(Episodio, Episodio.temporada_id == Temporada.id)
        .where(Temporada.obra_id == obra_id))).all()
    tocadas = {t for t, _ in episodios}
    for t, e in filas:
        if t.numero in temporadas:
            t.vigilada = True
            e.vigilado = True
        elif (t.numero, e.numero) in episodios:
            t.vigilada = True
            e.vigilado = True
        elif solo_esto:
            e.vigilado = False
            if t.numero not in tocadas:
                t.vigilada = False


@router.get("/{pid}", response_model=PeticionOut)
async def obtener(pid: int, actor: Actor = Depends(requiere("lectura")), s: AsyncSession = Depends(get_sesion)):
    return (await _con_detalle(s, [PeticionOut.de(await _cargar(s, pid, actor))]))[0]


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
