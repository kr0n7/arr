from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Float, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from sparrow.db import Base, ConId, ahora_col
from sparrow.models._util import check_en


class Fichero(ConId, Base):
    __tablename__ = "fichero"
    __table_args__ = {"schema": "biblioteca"}

    obra_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("catalogo.obra.id", ondelete="CASCADE"), index=True)
    episodio_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("catalogo.episodio.id", ondelete="SET NULL"), index=True
    )
    descarga_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("descargas.descarga.id", ondelete="SET NULL")
    )
    ruta: Mapped[str] = mapped_column(String(2000), unique=True)
    tamano: Mapped[int | None] = mapped_column(BigInteger)
    calidad: Mapped[str | None] = mapped_column(String(50))
    duracion_seg: Mapped[float | None] = mapped_column(Float)
    audio: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")  # idiomas de audio detectados
    subs: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")  # idiomas de subs internos
    dispositivo: Mapped[int | None] = mapped_column(BigInteger)  # st_dev
    inodo: Mapped[int | None] = mapped_column(BigInteger)  # st_ino, para detectar hardlinks
    creado: Mapped[datetime] = ahora_col()
    actualizado: Mapped[datetime] = ahora_col(onupdate=func.now())


class Subtitulo(ConId, Base):
    __tablename__ = "subtitulo"
    __table_args__ = (check_en("tipo", ("externo", "interno")), {"schema": "subtitulos"})

    fichero_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("biblioteca.fichero.id", ondelete="CASCADE"), index=True
    )
    idioma: Mapped[str] = mapped_column(String(10))
    tipo: Mapped[str] = mapped_column(String(10))
    proveedor: Mapped[str | None] = mapped_column(String(50))
    puntuacion: Mapped[int | None] = mapped_column(Integer)
    ruta: Mapped[str | None] = mapped_column(String(2000))
    forzado: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    creado: Mapped[datetime] = ahora_col()
