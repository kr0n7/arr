import importlib
import logging

from fastapi import APIRouter

log = logging.getLogger(__name__)

# Routers montados bajo /api/v1. Cada hilo añade aquí el suyo ("modulo:atributo").
# Si un módulo aún no existe en esta rama se ignora con un aviso.
ROUTERS: list[str] = [
    "sparrow.api.v1.auth:router",
    "sparrow.api.v1.usuarios:router",
    "sparrow.api.v1.tokens:router",
    "sparrow.api.v1.obras:router",
    "sparrow.api.v1.peticiones:router",
    "sparrow.api.v1.indexadores:router",
    "sparrow.api.v1.clientes:router",
    "sparrow.api.v1.descargas:router",
    "sparrow.api.v1.trabajos:router",
    "sparrow.api.v1.sistema:router",
    "sparrow.catalogo.api:router",
]


def construir() -> APIRouter:
    api = APIRouter(prefix="/api/v1")
    for ref in ROUTERS:
        modulo, _, attr = ref.partition(":")
        try:
            m = importlib.import_module(modulo)
        except ModuleNotFoundError as e:
            if e.name and modulo.startswith(e.name):
                log.info("router %s aún no existe", modulo)
                continue
            raise
        api.include_router(getattr(m, attr or "router"))
    return api
