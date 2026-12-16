from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from sparrow.indexadores.gobernador import PresupuestoAgotado, reservar, uso
from sparrow.models import Ajuste, Indexador, Llamada, Presupuesto


async def _indexador(s, *presup, activo=True):
    i = Indexador(nombre=f"idx{len(presup)}{activo}", tipo="hdolimpo", url_base="https://x/", activo=activo)
    i.presupuestos = [Presupuesto(**p) for p in presup]
    s.add(i)
    await s.commit()
    return i.id


async def test_limite_consultas(sesion):
    iid = await _indexador(sesion, {"ventana_segundos": 3600, "max_consultas": 3, "max_grabs": 1})
    for _ in range(3):
        async with reservar(sesion, iid) as ll:
            ll.codigo_http = 200
    with pytest.raises(PresupuestoAgotado) as e:
        async with reservar(sesion, iid, "rss", "rss"):
            pass
    assert e.value.libre_desde > datetime.now(UTC) + timedelta(minutes=59)
    # los grabs van aparte
    async with reservar(sesion, iid, "grab", "peticion"):
        pass
    with pytest.raises(PresupuestoAgotado):
        async with reservar(sesion, iid, "grab", "peticion"):
            pass
    u = (await uso(sesion, iid))[0]
    assert u["usado_consultas"] == 3 and u["usado_grabs"] == 1 and u["libre_desde"] is not None
    filas = (await sesion.execute(select(Llamada).order_by(Llamada.id))).scalars().all()
    assert len(filas) == 4 and filas[0].codigo_http == 200 and filas[0].resultado == "ok"
    assert all(f.latencia_ms is not None for f in filas)


async def test_error_cuenta_y_se_registra(sesion):
    iid = await _indexador(sesion, {"ventana_segundos": 3600, "max_consultas": 1})
    with pytest.raises(RuntimeError):
        async with reservar(sesion, iid):
            raise RuntimeError("403 de cloudflare")
    ll = (await sesion.execute(select(Llamada))).scalar_one()
    assert ll.resultado == "error" and "403" in ll.detalle
    with pytest.raises(PresupuestoAgotado):
        async with reservar(sesion, iid):
            pass


async def test_bloqueado_explicito(sesion):
    iid = await _indexador(sesion)
    async with reservar(sesion, iid) as ll:
        ll.resultado = "bloqueado"
        ll.codigo_http = 403
    assert (await sesion.execute(select(Llamada.resultado))).scalar_one() == "bloqueado"


async def test_intervalo_espera_o_falla(sesion):
    iid = await _indexador(sesion, {"ventana_segundos": 3600, "intervalo_min_segundos": 1})
    async with reservar(sesion, iid):
        pass
    t0 = datetime.now(UTC)
    async with reservar(sesion, iid):
        pass
    assert (datetime.now(UTC) - t0).total_seconds() >= 0.8
    with pytest.raises(PresupuestoAgotado):
        async with reservar(sesion, iid, espera_max=0):
            pass


async def test_inactivo_y_pausa(sesion):
    iid = await _indexador(sesion, activo=False)
    with pytest.raises(PresupuestoAgotado):
        async with reservar(sesion, iid):
            pass
    iid2 = await _indexador(sesion, {"ventana_segundos": 60})
    sesion.add(Ajuste(clave="indexadores.pausa_global", valor=True))
    await sesion.commit()
    with pytest.raises(PresupuestoAgotado) as e:
        async with reservar(sesion, iid2):
            pass
    assert "pausa" in e.value.motivo


async def test_presupuesto_global(sesion):
    a = await _indexador(sesion, {"ventana_segundos": 3600, "max_consultas": 10})
    b = Indexador(nombre="b", tipo="puntotorrent", url_base="https://y/")
    sesion.add(b)
    sesion.add(Ajuste(clave="indexadores.presupuesto_global", valor={"ventana_segundos": 3600, "max_consultas": 2}))
    await sesion.commit()
    async with reservar(sesion, a):
        pass
    async with reservar(sesion, b.id):
        pass
    with pytest.raises(PresupuestoAgotado) as e:
        async with reservar(sesion, a):
            pass
    assert "global" in e.value.motivo


async def test_concurrencia_no_se_pasa(sesion):
    import asyncio

    from sparrow import db

    iid = await _indexador(sesion, {"ventana_segundos": 3600, "max_consultas": 5})

    async def una():
        async with db.fabrica()() as s:
            try:
                async with reservar(s, iid, espera_max=0):
                    await asyncio.sleep(0.01)
                return True
            except PresupuestoAgotado:
                return False

    res = await asyncio.gather(*[una() for _ in range(15)])
    assert sum(res) == 5
