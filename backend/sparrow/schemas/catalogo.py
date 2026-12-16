from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from sparrow.schemas.comun import Modelo

TipoObra = Literal["pelicula", "serie"]


class AliasOut(Modelo):
    id: int
    titulo: str
    titulo_normalizado: str
    idioma: str | None
    origen: str


class ObraOut(Modelo):
    id: int
    tmdb_id: int
    tipo: TipoObra
    titulo: str
    titulo_original: str | None
    anio: int | None
    estado_tmdb: str | None
    resumen: str | None
    poster: str | None
    fondo: str | None
    idioma_original: str | None
    ids_externos: dict
    vigilada: bool
    raiz: str | None
    perfil_id: int | None
    orden_episodios: str
    actualizado_tmdb: datetime | None
    creado: datetime
    actualizado: datetime


class ObraDetalle(ObraOut):
    alias: list[AliasOut] = []


class ObraCrear(BaseModel):
    tmdb_id: int = Field(gt=0)
    tipo: TipoObra
    vigilada: bool = True
    raiz: str | None = None
    perfil_id: int | None = None


class ObraEditar(BaseModel):
    vigilada: bool | None = None
    raiz: str | None = None
    perfil_id: int | None = None
    orden_episodios: str | None = Field(None, pattern=r"^(emision|absoluto|grupo:[A-Za-z0-9]+)$")


class EpisodioOut(Modelo):
    id: int
    numero: int
    numero_absoluto: int | None
    titulo: str | None
    fecha_emision: date | None
    vigilado: bool


class TemporadaOut(Modelo):
    id: int
    numero: int
    nombre: str | None
    fecha_emision: date | None
    vigilada: bool
    episodios: list[EpisodioOut] = []
