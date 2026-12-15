from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from ecoarr.schemas.catalogo import ObraOut, TipoObra
from ecoarr.schemas.comun import Modelo

EstadoPeticion = Literal["pendiente", "aprobada", "buscando", "descargando", "disponible", "rechazada", "fallida"]


class PeticionCrear(BaseModel):
    tmdb_id: int = Field(gt=0)
    tipo: TipoObra
    temporadas: list[int] | None = None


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
    creada: datetime
    actualizada: datetime
    aprobada_por: int | None
    aprobada_en: datetime | None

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
            }
        )
