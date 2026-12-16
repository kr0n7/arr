from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from sparrow.schemas.comun import Modelo

TipoCliente = Literal["transmission", "qbittorrent"]


class Categoria(BaseModel):
    carpeta: str | None = Field(None, description="Carpeta de descarga para este tipo de obra (ruta del cliente)")
    etiqueta: str | None = Field(None, description="Etiqueta extra (label/tag) para este tipo de obra")


class MapeoRutas(BaseModel):
    remota: str = Field(description="Prefijo de ruta tal como lo ve el cliente de descargas")
    local: str = Field(description="El mismo sitio visto desde el contenedor")


class AjustesCliente(BaseModel):
    usuario: str | None = Field(None, description="Usuario, si no va en la sección de secretos")
    carpeta: str | None = Field(None, description="Carpeta de descarga por defecto (ruta del cliente)")
    categorias: dict[Literal["pelicula", "serie"], Categoria] = {}
    mapeo_rutas: MapeoRutas | None = None


class ClienteBase(BaseModel):
    tipo: TipoCliente
    url: str = Field(min_length=1, max_length=500, pattern=r"^https?://")
    secreto_ref: str | None = Field(None, max_length=100)
    ajustes: AjustesCliente = AjustesCliente()
    prioridad: int = 25
    activo: bool = True


class ClienteCrear(ClienteBase):
    nombre: str = Field(min_length=1, max_length=100)


class ClienteEditar(BaseModel):
    nombre: str | None = Field(None, min_length=1, max_length=100)
    tipo: TipoCliente | None = None
    url: str | None = Field(None, min_length=1, max_length=500, pattern=r"^https?://")
    secreto_ref: str | None = None
    ajustes: AjustesCliente | None = None
    prioridad: int | None = None
    activo: bool | None = None


class ClienteOut(Modelo):
    id: int
    nombre: str
    tipo: str
    url: str
    secreto_ref: str | None
    secreto_presente: bool = False
    ajustes: dict
    prioridad: int
    activo: bool
    creado: datetime
    actualizado: datetime


class PruebaCliente(BaseModel):
    ok: bool
    version: str | None = None
    detalle: str | None = None
