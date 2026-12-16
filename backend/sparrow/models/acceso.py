from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from sparrow.db import Base, ConId, ahora_col
from sparrow.models._util import check_en

ROLES = ("admin", "usuario")
AMBITOS = ("lectura", "peticiones", "admin")


class Usuario(ConId, Base):
    __tablename__ = "usuario"
    __table_args__ = (check_en("rol", ROLES), {"schema": "acceso"})

    usuario: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    rol: Mapped[str] = mapped_column(String(16), default="usuario")
    activo: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    creado: Mapped[datetime] = ahora_col()
    actualizado: Mapped[datetime] = ahora_col(onupdate=func.now())


class Sesion(ConId, Base):
    __tablename__ = "sesion"
    __table_args__ = {"schema": "acceso"}

    usuario_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("acceso.usuario.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    creada: Mapped[datetime] = ahora_col()
    ultimo_uso: Mapped[datetime] = ahora_col()
    caduca: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(512))

    usuario: Mapped[Usuario] = relationship(lazy="joined")


class Token(ConId, Base):
    __tablename__ = "token"
    __table_args__ = (check_en("ambito", AMBITOS), {"schema": "acceso"})

    usuario_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("acceso.usuario.id", ondelete="CASCADE"), index=True)
    nombre: Mapped[str] = mapped_column(String(100))
    prefijo: Mapped[str] = mapped_column(String(16), unique=True)
    secreto_hash: Mapped[str] = mapped_column(String(64))
    ambito: Mapped[str] = mapped_column(String(16))
    caduca: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ultimo_uso: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revocado: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    creado: Mapped[datetime] = ahora_col()

    usuario: Mapped[Usuario] = relationship(lazy="joined")


class IntentoLogin(ConId, Base):
    __tablename__ = "intento_login"
    __table_args__ = {"schema": "acceso"}

    usuario: Mapped[str] = mapped_column(String(64), index=True)
    ip: Mapped[str | None] = mapped_column(String(64))
    ok: Mapped[bool] = mapped_column(Boolean)
    fecha: Mapped[datetime] = ahora_col(index=True)
