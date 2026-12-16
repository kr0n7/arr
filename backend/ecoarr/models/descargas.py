from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Float, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from ecoarr.db import Base, ConId, ahora_col
from ecoarr.models._util import check_en

ESTADOS_DESCARGA = ("encolada", "descargando", "sembrando", "importada", "fallida", "eliminada")


class Descarga(ConId, Base):
    __tablename__ = "descarga"
    __table_args__ = (check_en("estado", ESTADOS_DESCARGA), {"schema": "descargas"})

    hash: Mapped[str] = mapped_column(String(64), unique=True)
    obra_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("catalogo.obra.id", ondelete="SET NULL"), index=True)
    episodio_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("catalogo.episodio.id", ondelete="SET NULL"))
    indexador_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("indexadores.indexador.id", ondelete="SET NULL")
    )
    release_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("decision.release.id", ondelete="SET NULL"))
    nombre: Mapped[str] = mapped_column(String(1000))
    estado: Mapped[str] = mapped_column(String(16), default="encolada", index=True)
    carpeta: Mapped[str | None] = mapped_column(String(1000))
    progreso: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")  # 0-1
    tamano: Mapped[int | None] = mapped_column(BigInteger)  # bytes
    velocidad_bps: Mapped[int | None] = mapped_column(BigInteger)  # bytes/s de bajada
    eta_segundos: Mapped[int | None] = mapped_column(BigInteger)
    ratio: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    segundos_seed: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    etiqueta: Mapped[str | None] = mapped_column(String(64))
    # False: el torrent ya estaba en Transmission (duplicado o adoptado del stack anterior).
    # Eco ARR nunca lo quita ni borra sus datos.
    propia: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    creado: Mapped[datetime] = ahora_col()
    actualizado: Mapped[datetime] = ahora_col(onupdate=func.now())
