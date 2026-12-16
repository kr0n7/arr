import asyncio

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

import sparrow.models  # noqa: F401  registra las tablas
from sparrow.config import ajustes
from sparrow.db import Base

config = context.config
target_metadata = Base.metadata


def _url() -> str:
    return config.get_main_option("sqlalchemy.url") or ajustes().bd_url


def _incluir(objeto, nombre, tipo, reflejado, comparado) -> bool:
    return not (tipo == "table" and nombre == "alembic_version")


def _configurar(conexion=None, **kw):
    context.configure(
        connection=conexion,
        target_metadata=target_metadata,
        include_schemas=True,
        compare_type=True,
        include_object=_incluir,
        **kw,
    )


def run_migrations_offline() -> None:
    _configurar(url=_url(), literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def _sync(conexion):
    _configurar(conexion)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = create_async_engine(_url())
    async with engine.connect() as con:
        await con.run_sync(_sync)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
