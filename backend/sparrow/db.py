from collections.abc import AsyncIterator
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, MetaData, func
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from sparrow.config import ajustes

CONVENCION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=CONVENCION)


class ConId:
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)


def ahora_col(**kw) -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), **kw)


_engine: AsyncEngine | None = None
_fabrica: async_sessionmaker[AsyncSession] | None = None


def engine() -> AsyncEngine:
    global _engine, _fabrica
    if _engine is None:
        _engine = create_async_engine(ajustes().bd_url, pool_pre_ping=True)
        _fabrica = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def fabrica() -> async_sessionmaker[AsyncSession]:
    engine()
    assert _fabrica is not None
    return _fabrica


async def cerrar() -> None:
    global _engine, _fabrica
    if _engine is not None:
        await _engine.dispose()
    _engine = _fabrica = None


async def get_sesion() -> AsyncIterator[AsyncSession]:
    async with fabrica()() as s:
        yield s
