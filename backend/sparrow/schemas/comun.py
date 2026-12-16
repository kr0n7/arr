from typing import Generic, TypeVar

from fastapi import Query
from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class Modelo(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Pagina(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limite: int
    desplazamiento: int


class Paginacion:
    def __init__(
        self,
        limite: int = Query(50, ge=1, le=200),
        desplazamiento: int = Query(0, ge=0),
    ):
        self.limite = limite
        self.desplazamiento = desplazamiento
