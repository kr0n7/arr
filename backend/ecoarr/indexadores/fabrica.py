"""Construye el adaptador de un indexador a partir de su configuración."""
from __future__ import annotations

import httpx
from pydantic import ValidationError

from .base import Adaptador
from .hdolimpo import HDOlimpo
from .http import ClienteIndexador, Reservar
from .huella import construir_huella
from .modelos import ConfigIndexador
from .plantilla import Plantilla
from .sesiones import AlmacenSesiones
from .web import MotorWeb, PuntoTorrent, UnionFansub

TIPOS: dict[str, type[Adaptador]] = {
    "hdolimpo": HDOlimpo,
    "puntotorrent": PuntoTorrent,
    "unionfansub": UnionFansub,
    "manual": MotorWeb,
}


def crear_adaptador(
    cfg: ConfigIndexador,
    reservar: Reservar,
    sesiones: AlmacenSesiones,
    prowlarr_user_agent: str | None,
    transporte: httpx.AsyncBaseTransport | None = None,
) -> Adaptador:
    try:
        clase = TIPOS[cfg.tipo]
    except KeyError:
        raise ValueError(f"Tipo de indexador desconocido: {cfg.tipo}") from None
    huella = construir_huella(cfg, prowlarr_user_agent)
    cliente = ClienteIndexador(cfg, huella, reservar, sesiones, transporte=transporte)
    return clase(cfg, cliente)


def validar_plantilla(datos: dict) -> list[str]:
    """Errores legibles para el formulario de la web (lista vacía = válida)."""
    try:
        Plantilla.model_validate(datos)
    except ValidationError as e:
        return [f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()]
    return []
