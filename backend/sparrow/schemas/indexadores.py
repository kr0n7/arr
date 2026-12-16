from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl

from sparrow.schemas.comun import Modelo

PerfilHuella = Literal["automatismo", "usuario", "identificado"]


class PresupuestoIn(BaseModel):
    ventana_segundos: int = Field(86400, ge=60)
    max_consultas: int | None = Field(None, ge=0)
    max_grabs: int | None = Field(None, ge=0)
    intervalo_min_segundos: int = Field(0, ge=0)


class PresupuestoOut(PresupuestoIn, Modelo):
    id: int


class PresupuestoUso(PresupuestoOut):
    usado_consultas: int
    usado_grabs: int
    libre_desde: datetime | None = Field(None, description="Cuándo vuelve a haber hueco si está agotado")


class IndexadorBase(BaseModel):
    tipo: str = Field(min_length=1, max_length=50)
    url_base: HttpUrl
    ajustes: dict = {}
    secreto_ref: str | None = None
    perfil_huella: PerfilHuella = "automatismo"
    cabeceras: dict[str, str] = {}
    prioridad: int = 25
    activo: bool = True


class IndexadorCrear(IndexadorBase):
    nombre: str = Field(min_length=1, max_length=100)
    presupuestos: list[PresupuestoIn] | None = Field(
        None, description="Si se omite, se aplica el presupuesto por defecto del perfil de huella"
    )


class IndexadorEditar(BaseModel):
    nombre: str | None = Field(None, min_length=1, max_length=100)
    tipo: str | None = None
    url_base: HttpUrl | None = None
    ajustes: dict | None = None
    secreto_ref: str | None = None
    perfil_huella: PerfilHuella | None = None
    cabeceras: dict[str, str] | None = None
    prioridad: int | None = None
    activo: bool | None = None


class IndexadorOut(Modelo):
    id: int
    nombre: str
    tipo: str
    url_base: str
    ajustes: dict
    secreto_ref: str | None
    secreto_presente: bool = False
    perfil_huella: PerfilHuella
    cabeceras: dict
    prioridad: int
    activo: bool
    presupuestos: list[PresupuestoOut]
    creado: datetime
    actualizado: datetime


class LlamadaOut(Modelo):
    id: int
    indexador_id: int
    tipo: str
    origen: str
    fecha: datetime
    resultado: str
    codigo_http: int | None
    latencia_ms: int | None
    detalle: str | None
