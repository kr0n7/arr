"""Selección del barrido continuo: lógica pura y el trabajo periódico contra BD."""
from sqlalchemy import select

from sparrow import db
from sparrow.descargas.trabajos import barrido_subtitulos
from sparrow.jobs import encolar, registro
from sparrow.jobs.cola import Contexto
from sparrow.models import Evento, Fichero, Obra, Subtitulo, Trabajo
from sparrow.subtitulos.barrido import EstadoFichero, seleccionar


def E(fid, **kw):
    base = dict(sondeado=True, necesita=True)
    base.update(kw)
    return EstadoFichero(fichero_id=fid, **base)


def test_seleccion_prioridad_y_saltos():
    estados = [
        E(1, sondeado=False, necesita=False),  # nunca sondeado: primero
        E(2),  # necesita y nunca buscado
        E(3, activo=True),  # con trabajo activo: fuera
        E(4, agotado=True),  # cadena agotada: fuera
        E(5, tiene_sub_es=True),  # ya tiene subtítulo: fuera
        E(6, necesita=False),  # no necesita: fuera
        E(7, busquedas=2),  # ya buscado, cadena viva o rota: fuera
        E(8, sondeado=False, necesita=False, activo=True),  # sin sondear pero activo: fuera
    ]
    assert seleccionar(estados) == [1, 2]


def test_seleccion_orden_y_limite():
    estados = [E(i, sondeado=False, necesita=False) for i in range(30, 0, -1)]
    ids = seleccionar(estados)
    assert ids == list(range(1, 26))  # orden por id y tope de 25 por pasada
    assert seleccionar(estados, limite=3) == [1, 2, 3]
    # Los nunca sondeados van antes que los que necesitan sin buscar.
    mezcla = [E(50), E(9, sondeado=False, necesita=False)]
    assert seleccionar(mezcla) == [9, 50]


async def _fichero(s, obra_id, ruta, **kw):
    f = Fichero(obra_id=obra_id, ruta=ruta, **kw)
    s.add(f)
    await s.flush()
    return f


async def test_barrido_encola_y_dedupe(sesion):
    registro.cargar_modulos()
    obra = Obra(tmdb_id=999001, tipo="pelicula", titulo="Barrido")
    sesion.add(obra)
    await sesion.flush()
    f1 = await _fichero(sesion, obra.id, "/x/sin-sondear.mkv")  # nunca sondeado
    f2 = await _fichero(sesion, obra.id, "/x/necesita.mkv", duracion_seg=100.0, audio=["en"], subs=["en"])
    f3 = await _fichero(sesion, obra.id, "/x/activo.mkv", duracion_seg=100.0, audio=["en"], subs=[])
    f4 = await _fichero(sesion, obra.id, "/x/agotado.mkv", duracion_seg=100.0, audio=["en"], subs=[])
    await _fichero(sesion, obra.id, "/x/con-es.mkv", duracion_seg=100.0, audio=["es"], subs=["es"])
    f6 = await _fichero(sesion, obra.id, "/x/ya-con-sub.mkv", duracion_seg=100.0, audio=["en"], subs=[])
    f7 = await _fichero(sesion, obra.id, "/x/ya-buscado.mkv", duracion_seg=100.0, audio=["ja"], subs=[])
    sesion.add(Subtitulo(fichero_id=f6.id, idioma="es", tipo="externo", proveedor="opensubtitlescom"))
    sesion.add(Evento(tipo="subtitulos_agotado", nivel="aviso", mensaje="agotado",
                      datos={"fichero_id": f4.id}))
    await sesion.commit()
    await encolar(sesion, "subtitulos.buscar", {"fichero_id": f3.id}, clave_unica=f"subs:{f3.id}")
    await encolar(sesion, "subtitulos.buscar", {"fichero_id": f7.id})

    ctx = Contexto(trabajo_id=0, tipo="subtitulos.barrido", intento=1, _fabrica=db.fabrica())
    res = await barrido_subtitulos(ctx, {})
    assert res["encolados"] == 2 and res["ids"] == [f1.id, f2.id]
    claves = set((await sesion.execute(
        select(Trabajo.clave_unica).where(Trabajo.tipo == "subtitulos.buscar",
                                         Trabajo.estado == "pendiente")
    )).scalars())
    assert claves == {f"subs:{f1.id}", f"subs:{f2.id}", f"subs:{f3.id}", None}
    # Segunda pasada inmediata: nada nuevo (dedupe por trabajo activo).
    res = await barrido_subtitulos(ctx, {})
    assert res["encolados"] == 0
