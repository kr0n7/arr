from datetime import date, datetime

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from sparrow.db import Base, ConId, ahora_col
from sparrow.models._util import check_en

TIPOS_OBRA = ("pelicula", "serie")
ORIGENES_ALIAS = ("tmdb_titulo", "tmdb_original", "tmdb_alternativo", "tmdb_traduccion", "manual")


class Obra(ConId, Base):
    __tablename__ = "obra"
    __table_args__ = (
        UniqueConstraint("tmdb_id", "tipo"),
        check_en("tipo", TIPOS_OBRA),
        {"schema": "catalogo"},
    )

    tmdb_id: Mapped[int] = mapped_column(Integer)
    tipo: Mapped[str] = mapped_column(String(16))
    titulo: Mapped[str] = mapped_column(String(500), default="")
    titulo_original: Mapped[str | None] = mapped_column(String(500))
    anio: Mapped[int | None] = mapped_column(Integer)
    estado_tmdb: Mapped[str | None] = mapped_column(String(50))
    resumen: Mapped[str | None] = mapped_column(Text)
    poster: Mapped[str | None] = mapped_column(String(255))
    fondo: Mapped[str | None] = mapped_column(String(255))
    idioma_original: Mapped[str | None] = mapped_column(String(10))
    ids_externos: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    vigilada: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    raiz: Mapped[str | None] = mapped_column(String(500))
    # Animación de origen japonés (TMDB): decide la raíz de anime si está configurada.
    anime: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    perfil_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("decision.perfil.id", ondelete="SET NULL"))
    orden_episodios: Mapped[str] = mapped_column(String(64), default="emision", server_default="emision")
    actualizado_tmdb: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Temporadas oficiales (TVDB / grupo TMDB / manual) ↔ absolutos TMDB.
    # Formato: sparrow.catalogo.numeracion.MapaTemporadas. Migración 0002_catalogo_mapa.
    mapa_temporadas: Mapped[dict | None] = mapped_column(JSONB)
    creado: Mapped[datetime] = ahora_col()
    actualizado: Mapped[datetime] = ahora_col(onupdate=func.now())

    alias: Mapped[list["Alias"]] = relationship(back_populates="obra", cascade="all, delete-orphan", lazy="selectin")
    temporadas: Mapped[list["Temporada"]] = relationship(
        back_populates="obra", cascade="all, delete-orphan", order_by="Temporada.numero"
    )


class Alias(ConId, Base):
    __tablename__ = "alias"
    __table_args__ = (
        check_en("origen", ORIGENES_ALIAS),
        Index(
            "ix_alias_titulo_normalizado_trgm",
            "titulo_normalizado",
            postgresql_using="gin",
            postgresql_ops={"titulo_normalizado": "gin_trgm_ops"},
        ),
        {"schema": "catalogo"},
    )

    obra_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("catalogo.obra.id", ondelete="CASCADE"), index=True)
    titulo: Mapped[str] = mapped_column(String(500))
    titulo_normalizado: Mapped[str] = mapped_column(String(500), index=True)
    idioma: Mapped[str | None] = mapped_column(String(10))
    origen: Mapped[str] = mapped_column(String(32))

    obra: Mapped[Obra] = relationship(back_populates="alias")


class Temporada(ConId, Base):
    __tablename__ = "temporada"
    __table_args__ = (UniqueConstraint("obra_id", "numero"), {"schema": "catalogo"})

    obra_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("catalogo.obra.id", ondelete="CASCADE"))
    numero: Mapped[int] = mapped_column(Integer)
    nombre: Mapped[str | None] = mapped_column(String(255))
    fecha_emision: Mapped[date | None] = mapped_column(Date)
    vigilada: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")

    obra: Mapped[Obra] = relationship(back_populates="temporadas")
    episodios: Mapped[list["Episodio"]] = relationship(
        back_populates="temporada", cascade="all, delete-orphan", order_by="Episodio.numero"
    )


class Episodio(ConId, Base):
    __tablename__ = "episodio"
    __table_args__ = (UniqueConstraint("temporada_id", "numero"), {"schema": "catalogo"})

    temporada_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("catalogo.temporada.id", ondelete="CASCADE"))
    obra_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("catalogo.obra.id", ondelete="CASCADE"), index=True)
    numero: Mapped[int] = mapped_column(Integer)
    numero_absoluto: Mapped[int | None] = mapped_column(Integer)
    titulo: Mapped[str | None] = mapped_column(String(500))
    fecha_emision: Mapped[date | None] = mapped_column(Date)
    vigilado: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")

    temporada: Mapped[Temporada] = relationship(back_populates="episodios")
