from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from sparrow.db import Base, ConId, ahora_col
from sparrow.models._util import check_en

PERFILES_HUELLA = ("automatismo", "usuario", "identificado")
TIPOS_LLAMADA = ("consulta", "grab", "rss", "login", "prueba")
TIPOS_CONSULTA = ("consulta", "rss", "login", "prueba")  # cuentan contra max_consultas
ORIGENES_LLAMADA = ("rss", "busqueda", "peticion", "manual")
RESULTADOS_LLAMADA = ("pendiente", "ok", "error", "bloqueado")


class Indexador(ConId, Base):
    __tablename__ = "indexador"
    __table_args__ = (check_en("perfil_huella", PERFILES_HUELLA), {"schema": "indexadores"})

    nombre: Mapped[str] = mapped_column(String(100), unique=True)
    tipo: Mapped[str] = mapped_column(String(50))
    url_base: Mapped[str] = mapped_column(String(500))
    ajustes: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    secreto_ref: Mapped[str | None] = mapped_column(String(100))
    perfil_huella: Mapped[str] = mapped_column(String(16), default="automatismo", server_default="automatismo")
    cabeceras: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    prioridad: Mapped[int] = mapped_column(Integer, default=25, server_default="25")
    activo: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    creado: Mapped[datetime] = ahora_col()
    actualizado: Mapped[datetime] = ahora_col(onupdate=func.now())

    presupuestos: Mapped[list["Presupuesto"]] = relationship(
        back_populates="indexador", cascade="all, delete-orphan", lazy="selectin", order_by="Presupuesto.ventana_segundos"
    )


class Presupuesto(ConId, Base):
    __tablename__ = "presupuesto"
    __table_args__ = {"schema": "indexadores"}

    indexador_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("indexadores.indexador.id", ondelete="CASCADE"), index=True
    )
    ventana_segundos: Mapped[int] = mapped_column(Integer, default=86400)
    max_consultas: Mapped[int | None] = mapped_column(Integer)
    max_grabs: Mapped[int | None] = mapped_column(Integer)
    intervalo_min_segundos: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    indexador: Mapped[Indexador] = relationship(back_populates="presupuestos")


class Llamada(ConId, Base):
    __tablename__ = "llamada"
    __table_args__ = (
        check_en("tipo", TIPOS_LLAMADA),
        check_en("origen", ORIGENES_LLAMADA),
        check_en("resultado", RESULTADOS_LLAMADA),
        {"schema": "indexadores"},
    )

    indexador_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("indexadores.indexador.id", ondelete="CASCADE")
    )
    tipo: Mapped[str] = mapped_column(String(16))
    origen: Mapped[str] = mapped_column(String(16))
    fecha: Mapped[datetime] = ahora_col()
    resultado: Mapped[str] = mapped_column(String(16), default="pendiente")
    codigo_http: Mapped[int | None] = mapped_column(Integer)
    latencia_ms: Mapped[int | None] = mapped_column(Integer)
    detalle: Mapped[str | None] = mapped_column(Text)
