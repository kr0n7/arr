from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from sparrow import db
from sparrow.indexadores.gobernador import PresupuestoAgotado
from sparrow.jobs import ErrorDefinitivo, cola, encolar, registro, trabajo
from sparrow.models import Trabajo

LLAMADAS: list = []


@trabajo("test.ok")
async def _ok(ctx, payload):
    LLAMADAS.append(payload)
    return {"eco": payload.get("x")}


@trabajo("test.falla", max_intentos=2)
async def _falla(ctx, payload):
    raise RuntimeError("boom")


@trabajo("test.definitivo")
async def _definitivo(ctx, payload):
    raise ErrorDefinitivo("no hay nada que hacer")


@trabajo("test.presupuesto")
async def _presupuesto(ctx, payload):
    raise PresupuestoAgotado(1, datetime.now(UTC) + timedelta(hours=2), "agotado")


async def _correr_uno(tipo):
    f = db.fabrica()
    async with f() as s:
        t = await cola.tomar(s, [tipo])
    assert t is not None
    return await cola.ejecutar(f, t)


async def _get(s, tid):
    return (await s.execute(select(Trabajo).where(Trabajo.id == tid).execution_options(populate_existing=True))).scalar_one()


async def test_encolar_dedupe(sesion):
    a = await encolar(sesion, "test.ok", {"x": 1}, clave_unica="k")
    b = await encolar(sesion, "test.ok", {"x": 2}, clave_unica="k")
    assert a == b
    c = await encolar(sesion, "test.ok", {"x": 3})
    assert c != a


async def test_ejecucion_ok(sesion):
    tid = await encolar(sesion, "test.ok", {"x": 7})
    assert await _correr_uno("test.ok") == "hecho"
    t = await _get(sesion, tid)
    assert t.resultado == {"eco": 7} and t.intentos == 1 and t.terminado is not None
    # tras terminar, la misma clave se puede volver a encolar
    await encolar(sesion, "test.ok", {}, clave_unica="z")
    await _correr_uno("test.ok")
    assert await encolar(sesion, "test.ok", {}, clave_unica="z") is not None


async def test_reintento_y_fallo(sesion):
    tid = await encolar(sesion, "test.falla")
    assert await _correr_uno("test.falla") == "pendiente"
    t = await _get(sesion, tid)
    assert t.programado_para > datetime.now(UTC) and "boom" in t.error
    await sesion.execute(update(Trabajo).where(Trabajo.id == tid).values(programado_para=datetime.now(UTC)))
    await sesion.commit()
    assert await _correr_uno("test.falla") == "fallido"


async def test_definitivo(sesion):
    await encolar(sesion, "test.definitivo")
    assert await _correr_uno("test.definitivo") == "fallido"


async def test_presupuesto_reprograma(sesion):
    tid = await encolar(sesion, "test.presupuesto")
    assert await _correr_uno("test.presupuesto") == "pendiente"
    t = await _get(sesion, tid)
    assert t.intentos == 0 and t.programado_para > datetime.now(UTC) + timedelta(minutes=110)


async def test_no_toma_futuros(sesion):
    await encolar(sesion, "test.ok", programado_para=datetime.now(UTC) + timedelta(hours=1))
    async with db.fabrica()() as s:
        assert await cola.tomar(s, ["test.ok"]) is None


async def test_periodicos_y_huerfanos(sesion):
    registro.cargar_modulos()
    await cola.planificar_periodicos(sesion)
    await cola.planificar_periodicos(sesion)
    n = (await sesion.execute(select(Trabajo).where(Trabajo.tipo == "sistema.limpieza"))).scalars().all()
    assert len(n) == 1
    assert await _correr_uno("sistema.limpieza") == "hecho"
    await cola.planificar_periodicos(sesion)
    sig = (
        await sesion.execute(select(Trabajo).where(Trabajo.tipo == "sistema.limpieza", Trabajo.estado == "pendiente"))
    ).scalar_one()
    assert sig.programado_para > datetime.now(UTC) + timedelta(hours=5)
    tid = await encolar(sesion, "test.ok")
    await sesion.execute(
        update(Trabajo).where(Trabajo.id == tid).values(estado="en_curso", iniciado=datetime.now(UTC) - timedelta(hours=1))
    )
    await sesion.commit()
    assert await cola.recuperar_huerfanos(sesion) == 1


async def test_worker_pasada(sesion):
    from sparrow.jobs.worker import Worker

    LLAMADAS.clear()
    await encolar(sesion, "test.ok", {"x": "w"})
    w = Worker(concurrencia=2)
    assert await w.una_pasada() >= 1
    import asyncio

    await asyncio.gather(*w._tareas)
    assert {"x": "w"} in LLAMADAS
