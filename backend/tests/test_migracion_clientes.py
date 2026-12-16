"""Migración 0005: la configuración anterior del cliente de descargas se convierte en un cliente."""
import asyncio
import os

from alembic import command
from alembic.config import Config
from sqlalchemy import text

from sparrow import db, secretos

from .conftest import RAIZ


def _cfg() -> Config:
    cfg = Config(os.path.join(RAIZ, "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", os.environ["SPARROW_BD_URL"])
    return cfg


async def _a(rev: str, bajar: bool = False) -> None:
    await db.cerrar()
    await asyncio.to_thread(command.downgrade if bajar else command.upgrade, _cfg(), rev)


async def _sql(q: str, **p):
    async with db.engine().begin() as c:
        return (await c.execute(text(q), p)).all() if q.lstrip().upper().startswith("SELECT") else \
            await c.execute(text(q), p)


async def test_instalacion_existente_conserva_el_cliente(monkeypatch):
    await _a("0004_peticion_episodio", bajar=True)
    try:
        monkeypatch.delenv("ECOARR_TRANSMISSION_URL", raising=False)
        monkeypatch.setattr(secretos, "_cache", {"transmission": {"password": "x"}})
        monkeypatch.setattr(secretos, "cargar", lambda recargar=False: {"transmission": {"password": "x"}})
        await _sql("INSERT INTO catalogo.obra (tmdb_id, tipo, titulo) VALUES (1, 'pelicula', 'X')")
        await _sql("INSERT INTO sistema.ajuste (clave, valor) VALUES ('descargas.carpeta', '\"/dl\"')")
        await _a("head")
        [(nombre, tipo, ref, aj)] = await _sql("SELECT nombre, tipo, secreto_ref, ajustes FROM descargas.cliente")
        assert (nombre, tipo, ref) == ("Transmission", "transmission", "transmission")
        assert aj["carpeta"] == "/dl" and aj["usuario"] and aj["categorias"]["serie"]["etiqueta"] == "sonarr"
        claves = {c for (c,) in await _sql("SELECT clave FROM sistema.ajuste")}
        assert "importacion.raices" in claves and "descargas.carpeta" not in claves
    finally:
        await _a("head")
        await _sql("TRUNCATE catalogo.obra, sistema.ajuste, descargas.cliente CASCADE")


async def test_instalacion_nueva_sin_cliente(monkeypatch):
    await _a("0004_peticion_episodio", bajar=True)
    monkeypatch.delenv("ECOARR_TRANSMISSION_URL", raising=False)
    monkeypatch.setattr(secretos, "cargar", lambda recargar=False: {})
    await _a("head")
    assert await _sql("SELECT id FROM descargas.cliente") == []
    assert await _sql("SELECT clave FROM sistema.ajuste") == []


async def test_url_por_variable_de_entorno(monkeypatch):
    await _a("0004_peticion_episodio", bajar=True)
    try:
        monkeypatch.setenv("ECOARR_TRANSMISSION_URL", "http://t:9091/transmission/rpc")
        monkeypatch.setenv("ECOARR_TRANSMISSION_USUARIO", "u")
        monkeypatch.setattr(secretos, "cargar", lambda recargar=False: {})
        await _a("head")
        [(url, aj)] = await _sql("SELECT url, ajustes FROM descargas.cliente")
        assert url == "http://t:9091/transmission/rpc" and aj == {"usuario": "u"}
    finally:
        await _sql("TRUNCATE descargas.cliente CASCADE")
