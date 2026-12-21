from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from sparrow.schemas.comun import Modelo


class Salud(BaseModel):
    estado: str
    bd: bool
    version: str


class EventoOut(Modelo):
    id: int
    tipo: str
    nivel: str
    mensaje: str
    obra_id: int | None
    datos: dict
    fecha: datetime


class AjusteOut(Modelo):
    clave: str
    valor: Any
    actualizado: datetime


class AjusteIn(BaseModel):
    valor: Any


class ProveedorSubtitulosOut(BaseModel):
    id: str
    nombre: str
    descripcion: str
    activo: bool
    requiere_cuenta: bool
    # Solo para los que requieren cuenta: si hay credenciales en el fichero
    # de secretos (nunca su valor). None = no aplica.
    credenciales_configuradas: bool | None = None
    limite_diario: int | None = None
    fuera_de_servicio: bool = False


class AvisoPruebaOut(BaseModel):
    ok: bool
    detalle: str


class TrabajoOut(Modelo):
    id: int
    tipo: str
    payload: dict
    estado: str
    prioridad: int
    intentos: int
    max_intentos: int
    programado_para: datetime
    clave_unica: str | None
    creado: datetime
    iniciado: datetime | None
    terminado: datetime | None
    error: str | None
    resultado: dict | None


class TrabajoCrear(BaseModel):
    tipo: str
    payload: dict = {}
    programado_para: datetime | None = None
    prioridad: int = 100


class TiposTrabajo(BaseModel):
    tipos: list[str]
    periodicos: dict[str, int]


class DescargaOut(Modelo):
    id: int
    hash: str
    obra_id: int | None
    episodio_id: int | None
    indexador_id: int | None
    release_id: int | None
    nombre: str
    estado: str
    carpeta: str | None
    progreso: float = Field(description="0-1")
    tamano: int | None
    velocidad_bps: int | None
    eta_segundos: int | None
    ratio: float
    segundos_seed: int
    etiqueta: str | None
    creado: datetime
    actualizado: datetime
