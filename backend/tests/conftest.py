import os

os.environ.setdefault("SPARROW_BD_URL", os.environ.get("ECOARR_BD_URL", "postgresql+asyncpg://ecoarr:ecoarr@localhost:5432/ecoarr_test"))
os.environ["SPARROW_SECRETOS"] = os.path.join(os.path.dirname(__file__), "secretos_test.toml")
os.environ["SPARROW_WEB_DIR"] = "/nonexistent"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from sparrow import db  # noqa: E402
from sparrow.models import ESQUEMAS  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(__file__))
CSRF = {"X-Requested-With": "sparrow"}


@pytest.fixture(scope="session", autouse=True)
async def esquema():
    async with db.engine().begin() as c:
        for e in ESQUEMAS:
            await c.execute(text(f"DROP SCHEMA IF EXISTS {e} CASCADE"))
        await c.execute(text("DROP TABLE IF EXISTS alembic_version"))
    cfg = Config(os.path.join(RAIZ, "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", os.environ["SPARROW_BD_URL"])
    await db.cerrar()
    import asyncio
    await asyncio.to_thread(command.upgrade, cfg, "head")
    yield
    await db.cerrar()


@pytest.fixture(autouse=True)
async def limpiar():
    async with db.engine().begin() as c:
        tablas = (
            await c.execute(
                text(
                    "SELECT schemaname || '.' || tablename FROM pg_tables "
                    "WHERE schemaname = ANY(:e)"
                ),
                {"e": list(ESQUEMAS)},
            )
        ).scalars().all()
        await c.execute(text(f"TRUNCATE {', '.join(tablas)} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
async def sesion():
    async with db.fabrica()() as s:
        yield s


@pytest.fixture
async def cliente():
    from sparrow.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def _cliente_logueado(usuario: str, password: str):
    from sparrow.main import app

    c = AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=CSRF)
    r = await c.post("/api/v1/auth/login", json={"usuario": usuario, "password": password})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
async def admin(cliente):
    r = await cliente.post("/api/v1/auth/setup", json={"usuario": "javi", "password": "secreto123"}, headers=CSRF)
    assert r.status_code == 201, r.text
    cliente.headers.update(CSRF)
    return cliente


@pytest.fixture
async def usuario(admin):
    r = await admin.post("/api/v1/usuarios", json={"usuario": "ana", "password": "secreto456", "rol": "usuario"})
    assert r.status_code == 201, r.text
    c = await _cliente_logueado("ana", "secreto456")
    yield c
    await c.aclose()
