from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from sparrow.db import Base, ConId, ahora_col
from sparrow.models._util import check_en
from sparrow.models.acceso import Usuario
from sparrow.models.catalogo import Obra

ESTADOS_PETICION = ("pendiente", "aprobada", "buscando", "descargando", "disponible", "rechazada", "fallida")
ESTADOS_ACTIVOS = ("pendiente", "aprobada", "buscando", "descargando")


class Peticion(ConId, Base):
    __tablename__ = "peticion"
    __table_args__ = (check_en("estado", ESTADOS_PETICION), {"schema": "peticiones"})

    obra_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("catalogo.obra.id", ondelete="CASCADE"), index=True)
    usuario_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("acceso.usuario.id", ondelete="SET NULL"), index=True
    )
    estado: Mapped[str] = mapped_column(String(16), default="pendiente", index=True)
    motivo: Mapped[str | None] = mapped_column(Text)
    creada: Mapped[datetime] = ahora_col()
    actualizada: Mapped[datetime] = ahora_col(onupdate=func.now())
    aprobada_por: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("acceso.usuario.id", ondelete="SET NULL"))
    aprobada_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    obra: Mapped[Obra] = relationship(lazy="joined")
    usuario: Mapped[Usuario | None] = relationship(foreign_keys=[usuario_id], lazy="joined")
    temporadas: Mapped[list["PeticionTemporada"]] = relationship(cascade="all, delete-orphan", lazy="selectin")
    # Si hay episodios, la petición se limita a ellos (numeración TMDB); si no, temporadas completas.
    episodios: Mapped[list["PeticionEpisodio"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class PeticionTemporada(Base):
    __tablename__ = "peticion_temporada"
    __table_args__ = {"schema": "peticiones"}

    peticion_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("peticiones.peticion.id", ondelete="CASCADE"), primary_key=True
    )
    numero: Mapped[int] = mapped_column(Integer, primary_key=True)


class PeticionEpisodio(Base):
    """Episodio pedido suelto, en numeración TMDB (temporada, número): no depende de que
    la obra tenga ya sus episodios sincronizados al crear la petición."""
    __tablename__ = "peticion_episodio"
    __table_args__ = {"schema": "peticiones"}

    peticion_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("peticiones.peticion.id", ondelete="CASCADE"), primary_key=True
    )
    temporada: Mapped[int] = mapped_column(Integer, primary_key=True)
    numero: Mapped[int] = mapped_column(Integer, primary_key=True)
