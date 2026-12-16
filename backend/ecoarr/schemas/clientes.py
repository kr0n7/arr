from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl

from ecoarr.schemas.comun import Modelo

TipoCliente = Literal["transmission", "qbittorrent"]


class ClienteCrear(BaseModel):
    nombre: str = Field(min_length=1, max_length=100)
    tipo: TipoCliente
    url: HttpUrl
    usuario: str | None = None
    secreto_ref: str | None = Field(None, description="Sección del fichero de secretos con `password`")
    ajustes: dict = {}
    prioridad: int = Field(1, ge=0, description="Menor = preferido para descargas nuevas")
    activo: bool = True


class ClienteEditar(BaseModel):
    nombre: str | None = Field(None, min_length=1, max_length=100)
    tipo: TipoCliente | None = None
    url: HttpUrl | None = None
    usuario: str | None = None
    secreto_ref: str | None = None
    ajustes: dict | None = None
    prioridad: int | None = Field(None, ge=0)
    activo: bool | None = None


class ClienteOut(Modelo):
    id: int
    nombre: str
    tipo: str
    url: str
    usuario: str | None
    secreto_ref: str | None
    ajustes: dict
    prioridad: int
    activo: bool
    creado: datetime
    actualizado: datetime
    secreto_presente: bool = False
    preferido: bool = False


class PruebaCliente(BaseModel):
    ok: bool
    version: str | None = None
    error: str | None = None
