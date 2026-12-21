"""El trabajo subtitulos.buscar: cadena de reintentos con clave única y tope,
y eventos de guardado / proveedores fallidos / cadena agotada.

Se simulan el sondeo y la búsqueda (las piezas con ffprobe y red); lo que se
prueba es la orquestación del trabajo contra la BD real.
"""
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from sparrow import db
from sparrow.descargas import trabajos as trabajos_descargas
from sparrow.jobs import cola, encolar, registro
from sparrow.models import Evento, Fichero, Obra, Subtitulo, Trabajo
from sparrow.subtitulos import buscador as mod_buscador
from sparrow.subtitulos import sondeo as mod_sondeo
from sparrow.subtitulos.buscador import ESPERAS, Candidato
from sparrow.subtitulos.sondeo import Pista, Sondeo

pytestmark = pytest.mark.asyncio


@pytest.fixture
def simulado(monkeypatch):
    """Sondeo que dice «audio en inglés, sin subs» y búsqueda configurable."""

    async def sondear_falso(video, ffprobe="ffprobe"):
        return Sondeo(duracion_seg=1200.0, audio=[Pista("en")], subs_internos=[], subs_externos=[])

    estado = {"resultado": None, "fallos": []}

    async def buscar_falso(video, titulo, anio, temporada, episodio, proveedores, contar, ahora,
                           idioma="es", puntuacion_minima=0, fallos=None):
        if fallos is not None:
            fallos.extend(estado["fallos"])
        return estado["resultado"]

    monkeypatch.setattr(mod_sondeo, "sondear", sondear_falso)
    monkeypatch.setattr(mod_buscador, "buscar_y_guardar", buscar_falso)
    # El trabajo importa las funciones dentro de la función: hay que parchear
    # también el nombre ya importado en el módulo de trabajos si lo hubiera.
    monkeypatch.setattr(trabajos_descargas, "buscar_y_guardar", buscar_falso, raising=False)
    return estado


async def _obra_y_fichero(sesion, ruta):
    obra = Obra(tmdb_id=999100, tipo="pelicula", titulo="Cadena")
    sesion.add(obra)
    await sesion.flush()
    f = Fichero(obra_id=obra.id, ruta=ruta)
    sesion.add(f)
    await sesion.commit()
    return obra, f


async def _correr_buscar():
    f = db.fabrica()
    async with f() as s:
        t = await cola.tomar(s, ["subtitulos.buscar"])
    assert t is not None
    return await cola.ejecutar(f, t)


async def _trabajos(sesion, fid):
    return (await sesion.execute(
        select(Trabajo).where(Trabajo.tipo == "subtitulos.buscar").order_by(Trabajo.id)
    )).scalars().all()


async def test_cadena_con_clave_y_evento_de_fallos(sesion, simulado, tmp_path):
    registro.cargar_modulos()
    simulado["fallos"] = ["provfalso (búsqueda): RuntimeError: boom"]
    ruta = str(tmp_path / "Peli.mkv")
    Path(ruta).write_bytes(b"")
    obra, f = await _obra_y_fichero(sesion, ruta)
    await encolar(sesion, "subtitulos.buscar", {"fichero_id": f.id}, clave_unica=f"subs:{f.id}")

    assert await _correr_buscar() == "hecho"
    trabajos = await _trabajos(sesion, f.id)
    assert len(trabajos) == 2
    sucesor = trabajos[1]
    assert sucesor.clave_unica == f"subs:{f.id}" and sucesor.estado == "pendiente"
    assert sucesor.payload["intentos"] == 1
    assert sucesor.programado_para > datetime.now(UTC) + timedelta(hours=5)
    eventos = (await sesion.execute(
        select(Evento).where(Evento.tipo == "subtitulos_proveedores_fallidos")
    )).scalars().all()
    assert len(eventos) == 1 and eventos[0].datos["fichero_id"] == f.id


async def test_cadena_agotada_no_reencola(sesion, simulado, tmp_path):
    registro.cargar_modulos()
    ruta = str(tmp_path / "Peli2.mkv")
    Path(ruta).write_bytes(b"")
    obra, f = await _obra_y_fichero(sesion, ruta)
    await encolar(sesion, "subtitulos.buscar",
                  {"fichero_id": f.id, "intentos": len(ESPERAS)}, clave_unica=f"subs:{f.id}")

    assert await _correr_buscar() == "hecho"
    trabajos = await _trabajos(sesion, f.id)
    assert len(trabajos) == 1 and trabajos[0].resultado.get("agotado") is True
    eventos = (await sesion.execute(
        select(Evento).where(Evento.tipo == "subtitulos_agotado")
    )).scalars().all()
    assert len(eventos) == 1 and eventos[0].datos["fichero_id"] == f.id


async def test_guardado_registra_subtitulo_y_evento(sesion, simulado, tmp_path):
    registro.cargar_modulos()
    ruta = tmp_path / "Peli3.mkv"
    ruta.write_bytes(b"")
    destino = tmp_path / "Peli3.es.srt"
    destino.write_text("1\n00:00:01,000 --> 00:00:02,000\nHola\n")
    simulado["resultado"] = (destino, Candidato("opensubtitlescom", "es", 500, "x", True))
    obra, f = await _obra_y_fichero(sesion, str(ruta))
    await encolar(sesion, "subtitulos.buscar", {"fichero_id": f.id}, clave_unica=f"subs:{f.id}")

    assert await _correr_buscar() == "hecho"
    subs = (await sesion.execute(select(Subtitulo).where(Subtitulo.fichero_id == f.id))).scalars().all()
    assert len(subs) == 1 and subs[0].proveedor == "opensubtitlescom"
    eventos = (await sesion.execute(
        select(Evento).where(Evento.tipo == "subtitulo_guardado")
    )).scalars().all()
    assert len(eventos) == 1 and eventos[0].datos["fichero_id"] == f.id
