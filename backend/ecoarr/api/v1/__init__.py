import importlib
import logging

from fastapi import APIRouter

log = logging.getLogger(__name__)

# Routers montados bajo /api/v1. Cada módulo añade aquí el suyo ("modulo:atributo").
# Si un módulo aún no existe en esta rama se ignora con un aviso.
ROUTERS: list[str] = [
    "ecoarr.api.v1.auth:router",
    "ecoarr.api.v1.usuarios:router",
    "ecoarr.api.v1.tokens:router",
    "ecoarr.api.v1.obras:router",
    "ecoarr.api.v1.peticiones:router",
    "ecoarr.api.v1.indexadores:router",
    "ecoarr.api.v1.clientes:router",
    "ecoarr.api.v1.descargas:router",
    "ecoarr.api.v1.trabajos:router",
    "ecoarr.api.v1.sistema:router",
    "ecoarr.catalogo.api:router",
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
