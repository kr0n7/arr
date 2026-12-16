"""Registro de tipos de trabajo. Cada módulo registra los suyos con @trabajo / @periodico."""
import importlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)

Manejador = Callable[["Contexto", dict], Awaitable[dict | None]]  # noqa: F821

# Módulos que el worker importa al arrancar para registrar sus trabajos.
# Cada módulo con trabajos se añade aquí (si el módulo aún no existe, se avisa y se sigue).
MODULOS_TRABAJOS: list[str] = [
    "ecoarr.jobs.sistema",
    "ecoarr.catalogo.trabajos",
    "ecoarr.indexadores.trabajos",
    "ecoarr.descargas.trabajos",
]


@dataclass
class Definicion:
    tipo: str
    funcion: Manejador
    max_intentos: int = 3
    cada_segundos: int | None = None
    prioridad: int = 100


TRABAJOS: dict[str, Definicion] = {}


def trabajo(tipo: str, *, max_intentos: int = 3, prioridad: int = 100):
    def deco(f: Manejador) -> Manejador:
        TRABAJOS[tipo] = Definicion(tipo, f, max_intentos=max_intentos, prioridad=prioridad)
        return f

    return deco


def periodico(tipo: str, *, cada_segundos: int, max_intentos: int = 1, prioridad: int = 100):
    def deco(f: Manejador) -> Manejador:
        TRABAJOS[tipo] = Definicion(tipo, f, max_intentos=max_intentos, cada_segundos=cada_segundos, prioridad=prioridad)
        return f

    return deco


def cargar_modulos() -> None:
    for nombre in MODULOS_TRABAJOS:
        try:
            importlib.import_module(nombre)
        except ModuleNotFoundError as e:
            if e.name and nombre.startswith(e.name):
                log.info("módulo de trabajos %s aún no existe", nombre)
            else:
                raise


def periodicos() -> dict[str, int]:
    return {t: d.cada_segundos for t, d in TRABAJOS.items() if d.cada_segundos}


def tipos() -> list[str]:
    return sorted(TRABAJOS)


def info(tipo: str) -> Definicion | None:
    return TRABAJOS.get(tipo)


def _limpiar_para_tests() -> dict[str, Any]:
    return dict(TRABAJOS)
