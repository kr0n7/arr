"""Detalle del estado de serie: en_emision, faltan_emitidos y proximo_episodio.

El estado (`disponible`/`parcial`) no cambia; el detalle permite a la GUI
distinguir una serie completa de una en emisión al día, y cuantificar la parcial.
"""

from datetime import date, timedelta

from sparrow.catalogo.estado import estados
from sparrow.catalogo.modelos import TipoObra
from sparrow.models import biblioteca as b
from sparrow.models import catalogo as m

HOY = date.today()
PASADO = HOY - timedelta(days=7)
FUTURO = HOY + timedelta(days=7)


async def _serie(s, tmdb_id: int, estado_tmdb: str, fechas: list[date | None], con_fichero: int = 0) -> int:
    obra = m.Obra(tmdb_id=tmdb_id, tipo="serie", titulo=f"Serie {tmdb_id}", estado_tmdb=estado_tmdb, vigilada=True)
    s.add(obra)
    await s.flush()
    t = m.Temporada(obra_id=obra.id, numero=1, vigilada=True)
    s.add(t)
    await s.flush()
    eps = []
    for n, fecha in enumerate(fechas, start=1):
        ep = m.Episodio(obra_id=obra.id, temporada_id=t.id, numero=n, fecha_emision=fecha, vigilado=True)
        s.add(ep)
        eps.append(ep)
    await s.flush()
    for ep in eps[:con_fichero]:
        s.add(b.Fichero(obra_id=obra.id, episodio_id=ep.id, ruta=f"/series/{tmdb_id}/S01E{ep.numero:02d}.mkv"))
    await s.commit()
    return obra.id


async def test_en_emision_al_dia_no_es_completa(sesion):
    # 3 emitidos con fichero y 1 futuro: disponible, pero sigue en emisión.
    await _serie(sesion, 501, "Returning Series", [PASADO, PASADO, PASADO, FUTURO], con_fichero=3)
    e = (await estados(sesion, [(TipoObra.SERIE, 501)], por_temporada=True))[(TipoObra.SERIE, 501)]
    assert e.estado == "disponible"
    assert e.en_emision is True
    assert e.faltan_emitidos == 0
    assert e.proximo_episodio == FUTURO
    assert e.faltan_por_temporada == {1: 0}
    assert e.proximo_por_temporada == {1: FUTURO}


async def test_terminada_completa_sin_proximo(sesion):
    await _serie(sesion, 502, "Ended", [PASADO, PASADO], con_fichero=2)
    e = (await estados(sesion, [(TipoObra.SERIE, 502)]))[(TipoObra.SERIE, 502)]
    assert e.estado == "disponible"
    assert e.en_emision is False
    assert e.faltan_emitidos == 0
    assert e.proximo_episodio is None


async def test_parcial_cuenta_los_que_faltan(sesion):
    # 4 emitidos vigilados, 1 con fichero: parcial y faltan 3.
    await _serie(sesion, 503, "Returning Series", [PASADO, PASADO, PASADO, PASADO, FUTURO], con_fichero=1)
    e = (await estados(sesion, [(TipoObra.SERIE, 503)]))[(TipoObra.SERIE, 503)]
    assert e.estado == "parcial"
    assert e.en_emision is True
    assert e.faltan_emitidos == 3
    assert e.proximo_episodio == FUTURO


async def test_pelicula_sin_detalle(sesion):
    obra = m.Obra(tmdb_id=504, tipo="pelicula", titulo="Peli", estado_tmdb="Released", vigilada=True)
    sesion.add(obra)
    await sesion.flush()
    sesion.add(b.Fichero(obra_id=obra.id, ruta="/peliculas/peli.mkv"))
    await sesion.commit()
    e = (await estados(sesion, [(TipoObra.PELICULA, 504)]))[(TipoObra.PELICULA, 504)]
    assert e.estado == "disponible"
    assert e.en_emision is False and e.faltan_emitidos == 0 and e.proximo_episodio is None
