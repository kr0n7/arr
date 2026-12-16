from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow import __version__, ajustes_app
from sparrow.auth.deps import Actor, requiere
from sparrow.db import get_sesion
from sparrow.errores import ErrorApi, no_encontrado
from sparrow.models import Ajuste, Evento
from sparrow.schemas.comun import Pagina, Paginacion
from sparrow.schemas.sistema import AjusteIn, AjusteOut, EventoOut, Salud

router = APIRouter(prefix="/sistema", tags=["sistema"])


@router.get("/salud", response_model=Salud)
async def salud(s: AsyncSession = Depends(get_sesion)):
    try:
        await s.execute(text("SELECT 1"))
        bd = True
    except Exception:  # noqa: BLE001
        bd = False
    return Salud(estado="ok" if bd else "degradado", bd=bd, version=__version__)


@router.get("/eventos", response_model=Pagina[EventoOut])
async def eventos(
    tipo: str | None = None,
    obra_id: int | None = None,
    pag: Paginacion = Depends(),
    _: Actor = Depends(requiere("lectura")),
    s: AsyncSession = Depends(get_sesion),
):
    filtro = []
    if tipo:
        filtro.append(Evento.tipo == tipo)
    if obra_id:
        filtro.append(Evento.obra_id == obra_id)
    total = (await s.execute(select(func.count()).select_from(Evento).where(*filtro))).scalar_one()
    items = (
        await s.execute(select(Evento).where(*filtro).order_by(Evento.fecha.desc(), Evento.id.desc()).limit(pag.limite).offset(pag.desplazamiento))
    ).scalars().all()
    return Pagina(items=[EventoOut.model_validate(e) for e in items], total=total, limite=pag.limite, desplazamiento=pag.desplazamiento)


@router.get("/ajustes", response_model=list[AjusteOut])
async def ajustes_listar(_: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    return (await s.execute(select(Ajuste).order_by(Ajuste.clave))).scalars().all()


@router.get("/ajustes/{clave}")
async def ajuste_leer(clave: str, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    """Valor efectivo: el guardado o, si no hay, el de por defecto (`defecto: true`)."""
    fila = await s.get(Ajuste, clave)
    if fila is not None:
        return {"clave": clave, "valor": fila.valor, "defecto": False}
    if clave not in ajustes_app.DEFECTOS:
        raise no_encontrado("ajuste")
    return {"clave": clave, "valor": ajustes_app.DEFECTOS[clave], "defecto": True}


@router.put("/ajustes/{clave}", response_model=AjusteOut)
async def ajuste_guardar(clave: str, datos: AjusteIn, _: Actor = Depends(requiere("admin")), s: AsyncSession = Depends(get_sesion)):
    if clave == "importacion.raices":
        datos.valor = _validar_raices(datos.valor)
    stmt = insert(Ajuste).values(clave=clave, valor=datos.valor)
    stmt = stmt.on_conflict_do_update(index_elements=["clave"], set_={"valor": stmt.excluded.valor, "actualizado": func.now()})
    await s.execute(stmt)
    await s.commit()
    return await s.get(Ajuste, clave, populate_existing=True)


def _validar_raices(v) -> dict:
    """pelicula y serie obligatorias; anime_pelicula/anime_serie opcionales. Rutas absolutas."""
    if not isinstance(v, dict):
        raise ErrorApi(422, "importacion.raices debe ser un objeto")
    fuera = {}
    for k in ("pelicula", "serie", "anime_pelicula", "anime_serie"):
        ruta = (v.get(k) or "").strip()
        if not ruta:
            if k in ("pelicula", "serie"):
                raise ErrorApi(422, f"falta la carpeta de «{k}»")
            continue
        if not ruta.startswith("/"):
            raise ErrorApi(422, f"«{k}» debe ser una ruta absoluta del contenedor")
        fuera[k] = ruta.rstrip("/") or "/"
    return fuera
