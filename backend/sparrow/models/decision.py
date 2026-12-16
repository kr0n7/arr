from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from sparrow.db import Base, ConId, ahora_col


class Perfil(ConId, Base):
    __tablename__ = "perfil"
    __table_args__ = {"schema": "decision"}

    nombre: Mapped[str] = mapped_column(String(100), unique=True)
    calidades: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    max_mb_minuto: Mapped[int | None] = mapped_column(Integer)
    idioma_requerido: Mapped[str | None] = mapped_column(String(10))
    preferir_castellano: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    permitir_mejoras: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class Release(ConId, Base):
    __tablename__ = "release"
    __table_args__ = {"schema": "decision"}

    indexador_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("indexadores.indexador.id", ondelete="SET NULL"), index=True
    )
    obra_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("catalogo.obra.id", ondelete="CASCADE"), index=True)
    episodio_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("catalogo.episodio.id", ondelete="SET NULL"))
    titulo: Mapped[str] = mapped_column(String(1000))
    guid: Mapped[str | None] = mapped_column(String(1000), index=True)
    url_descarga: Mapped[str | None] = mapped_column(Text)
    tamano: Mapped[int | None] = mapped_column(BigInteger)
    seeders: Mapped[int | None] = mapped_column(Integer)
    publicado: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    parseo: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    puntuacion: Mapped[int | None] = mapped_column(Integer)
    rechazo: Mapped[str | None] = mapped_column(Text)
    visto: Mapped[datetime] = ahora_col()
