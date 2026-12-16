from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from sparrow.db import Base, ConId, ahora_col
from sparrow.models._util import check_en

ESTADOS_TRABAJO = ("pendiente", "en_curso", "hecho", "fallido", "cancelado")
NIVELES = ("info", "aviso", "error")


class Trabajo(ConId, Base):
    __tablename__ = "trabajo"
    __table_args__ = (
        check_en("estado", ESTADOS_TRABAJO),
        Index("ix_trabajo_cola", "estado", "prioridad", "programado_para"),
        Index(
            "uq_trabajo_clave_activa",
            "clave_unica",
            unique=True,
            postgresql_where=text("estado IN ('pendiente', 'en_curso') AND clave_unica IS NOT NULL"),
        ),
        {"schema": "sistema"},
    )

    tipo: Mapped[str] = mapped_column(String(100), index=True)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    estado: Mapped[str] = mapped_column(String(16), default="pendiente", server_default="pendiente")
    prioridad: Mapped[int] = mapped_column(Integer, default=100, server_default="100")
    intentos: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    max_intentos: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    programado_para: Mapped[datetime] = ahora_col()
    clave_unica: Mapped[str | None] = mapped_column(String(255))
    creado: Mapped[datetime] = ahora_col()
    iniciado: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    terminado: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    resultado: Mapped[dict | None] = mapped_column(JSONB)


class Evento(ConId, Base):
    __tablename__ = "evento"
    __table_args__ = (check_en("nivel", NIVELES), {"schema": "sistema"})

    tipo: Mapped[str] = mapped_column(String(100), index=True)
    nivel: Mapped[str] = mapped_column(String(8), default="info", server_default="info")
    mensaje: Mapped[str] = mapped_column(Text)
    obra_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("catalogo.obra.id", ondelete="SET NULL"), index=True)
    datos: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    fecha: Mapped[datetime] = ahora_col(index=True)


class Ajuste(Base):
    __tablename__ = "ajuste"
    __table_args__ = {"schema": "sistema"}

    clave: Mapped[str] = mapped_column(String(100), primary_key=True)
    valor: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSONB)
    actualizado: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
