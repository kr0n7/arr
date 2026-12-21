from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from sparrow.schemas.catalogo import ObraOut, TipoObra
from sparrow.schemas.comun import Modelo

EstadoPeticion = Literal["pendiente", "aprobada", "buscando", "descargando", "disponible", "rechazada", "fallida"]


class EpisodioRef(BaseModel):
    """Episodio en numeración TMDB."""
    temporada: int = Field(ge=0)
    numero: int = Field(ge=1)


class PeticionCrear(BaseModel):
    tmdb_id: int = Field(gt=0)
    tipo: TipoObra
    temporadas: list[int] | None = Field(None, description="Temporadas TMDB completas")
    episodios: list[EpisodioRef] | None = Field(
        None, max_length=5000, description="Episodios sueltos (numeración TMDB); se suman a las temporadas")


class Rechazo(BaseModel):
    motivo: str | None = None


class PeticionOut(Modelo):
    id: int
    obra_id: int
    obra: ObraOut
    usuario_id: int | None
    usuario: str | None = None
    estado: EstadoPeticion
    motivo: str | None
    temporadas: list[int] = []
    episodios: list[EpisodioRef] = []
    creada: datetime
    actualizada: datetime
    aprobada_por: int | None
    aprobada_en: datetime | None
    # Estado de la obra en la biblioteca con su detalle (lo rellena la API al
    # listar/obtener; ver catalogo/estado.py). None si la obra no está en BD.
    estado_biblioteca: str | None = None
    en_emision: bool = False
    faltan_emitidos: int = 0
    proximo_episodio_fecha: date | None = None

    @classmethod
    def de(cls, p) -> "PeticionOut":
        return cls.model_validate(
            {
                **{k: getattr(p, k) for k in (
                    "id", "obra_id", "obra", "usuario_id", "estado", "motivo", "creada",
                    "actualizada", "aprobada_por", "aprobada_en",
                )},
                "usuario": p.usuario.usuario if p.usuario else None,
                "temporadas": sorted(t.numero for t in p.temporadas),
                "episodios": [{"temporada": e.temporada, "numero": e.numero}
                              for e in sorted(p.episodios, key=lambda e: (e.temporada, e.numero))],
            }
        )
