"""Dobles de prueba: reservar() del núcleo y transporte HTTP."""
from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx


@dataclass
class LlamadaFalsa:
    indexador_id: int
    tipo: str
    origen: str
    codigo_http: int | None = None
    detalle: str | None = None
    resultado: str = "pendiente"


class ReservarFalso:
    """Imita gobernador.reservar: registra antes de salir, limita por tipo."""

    def __init__(self, max_consultas: int | None = None, max_grabs: int | None = None):
        self.llamadas: list[LlamadaFalsa] = []
        self.max_consultas = max_consultas
        self.max_grabs = max_grabs

    def _usados(self, grab: bool) -> int:
        return sum(1 for l in self.llamadas if (l.tipo == "grab") == grab)

    @asynccontextmanager
    async def __call__(self, indexador_id, tipo, origen):
        from tests.indexadores.falsos import PresupuestoAgotadoFalso

        grab = tipo == "grab"
        maximo = self.max_grabs if grab else self.max_consultas
        if maximo is not None and self._usados(grab) >= maximo:
            raise PresupuestoAgotadoFalso(tipo)
        ll = LlamadaFalsa(indexador_id, tipo, origen)
        self.llamadas.append(ll)
        try:
            yield ll
            ll.resultado = "ok"
        except Exception:
            ll.resultado = "error"
            raise


class PresupuestoAgotadoFalso(Exception):
    pass


class Grabadora:
    """Transporte que guarda cada petición y responde con una función."""

    def __init__(self, responder):
        self.peticiones: list[httpx.Request] = []
        self.responder = responder

    def transporte(self) -> httpx.MockTransport:
        def manejar(req: httpx.Request) -> httpx.Response:
            self.peticiones.append(req)
            return self.responder(req)

        return httpx.MockTransport(manejar)


async def sin_espera(_s: float) -> None:
    return None
