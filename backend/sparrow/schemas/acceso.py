from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from sparrow.auth.seguridad import PASSWORD_MIN
from sparrow.schemas.comun import Modelo

Rol = Literal["admin", "usuario"]
Ambito = Literal["lectura", "peticiones", "admin"]
NombreUsuario = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._@-]+$")


class Login(BaseModel):
    usuario: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)


class Setup(BaseModel):
    usuario: str = NombreUsuario
    password: str = Field(min_length=PASSWORD_MIN, max_length=1024)


class CambioPassword(BaseModel):
    actual: str
    nueva: str = Field(min_length=PASSWORD_MIN, max_length=1024)


class EstadoAuth(BaseModel):
    configurado: bool


class UsuarioOut(Modelo):
    id: int
    usuario: str
    rol: Rol
    activo: bool
    creado: datetime


class Yo(BaseModel):
    usuario: UsuarioOut
    ambito: Ambito
    via: Literal["sesion", "token"]


class UsuarioCrear(BaseModel):
    usuario: str = NombreUsuario
    password: str = Field(min_length=PASSWORD_MIN, max_length=1024)
    rol: Rol = "usuario"


class UsuarioEditar(BaseModel):
    rol: Rol | None = None
    activo: bool | None = None
    password: str | None = Field(None, min_length=PASSWORD_MIN, max_length=1024)


class TokenCrear(BaseModel):
    nombre: str = Field(min_length=1, max_length=100)
    ambito: Ambito = "lectura"
    caduca_en: datetime | None = None


class TokenOut(Modelo):
    id: int
    usuario_id: int
    nombre: str
    prefijo: str
    ambito: Ambito
    caduca: datetime | None
    ultimo_uso: datetime | None
    revocado: bool
    creado: datetime


class TokenCreado(TokenOut):
    token: str = Field(description="Token completo. Solo se muestra esta vez.")
