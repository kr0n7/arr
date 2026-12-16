"""Clientes torrent configurables (descargas.cliente), como los indexadores.

- Cada cliente: tipo (transmission, qbittorrent), url, usuario y `secreto_ref` (sección del
  fichero de secretos con `password`). Se dan de alta, se paran y se prueban desde la API/GUI.
- Las descargas nuevas van al cliente activo de menor `prioridad`; cada descarga recuerda su
  cliente (`descarga.cliente_id`) para seguirla aunque luego cambie el preferido.
- Sin ningún cliente en la base se usa el de la configuración (ECOARR_TRANSMISSION_URL /
  ECOARR_TRANSMISSION_USUARIO y la sección [transmission] de secretos), por compatibilidad.
"""
from __future__ import annotations

from typing import Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ecoarr.config import ajustes
from ecoarr.models import ClienteDescarga
from ecoarr.secretos import secreto

from .qbittorrent import QBittorrent
from .transmission import ErrorTransmission, Torrent, Transmission

TIPOS = {
    "transmission": {"nombre": "Transmission", "url": "http://servidor:9091/transmission/rpc", "clase": Transmission},
    "qbittorrent": {"nombre": "qBittorrent", "url": "http://servidor:8080", "clase": QBittorrent},
}


class ClienteTorrent(Protocol):
    async def version(self) -> str: ...
    async def anadir(self, *, torrent: bytes | None = None, magnet: str | None = None,
                     carpeta: str | None = None, etiquetas: list[str] | None = None) -> tuple[str, bool]: ...
    async def torrents(self, hashes: list[str] | None = None) -> list[Torrent]: ...
    async def quitar(self, hash_: str, borrar_datos: bool) -> None: ...
    async def cerrar(self) -> None: ...


class SinCliente(ErrorTransmission):
    pass


def _transporte():
    from ecoarr.indexadores import servicio  # los tests inyectan aquí el transporte simulado

    return servicio.TRANSPORTE


def _opcional(clave: str) -> str | None:
    try:
        v = secreto(clave)
    except KeyError:
        return None
    return None if v in (None, "") else str(v)


def construir(fila: ClienteDescarga) -> ClienteTorrent:
    clase = TIPOS[fila.tipo]["clase"]
    password = _opcional(f"{fila.secreto_ref}.password") if fila.secreto_ref else None
    return clase(fila.url, fila.usuario or None, password, transporte=_transporte())


def desde_config() -> ClienteTorrent | None:
    cfg = ajustes()
    url = _opcional("transmission.url") or cfg.transmission_url
    if not url:
        return None
    return Transmission(url, _opcional("transmission.usuario") or cfg.transmission_usuario,
                        _opcional("transmission.password"), transporte=_transporte())


async def preferido(s: AsyncSession) -> ClienteDescarga | None:
    return (await s.execute(
        select(ClienteDescarga).where(ClienteDescarga.activo.is_(True))
        .order_by(ClienteDescarga.prioridad, ClienteDescarga.id).limit(1))).scalar_one_or_none()


async def abrir(s: AsyncSession, cliente_id: int | None = None) -> tuple[ClienteTorrent, int | None]:
    """(cliente, id) para `cliente_id`, o el preferido si es None o ya no existe.
    Sin clientes en la base, el de la configuración (id None)."""
    fila = await s.get(ClienteDescarga, cliente_id) if cliente_id else None
    if fila is None:
        fila = await preferido(s)
    if fila is not None:
        return construir(fila), fila.id
    if (c := desde_config()) is not None:
        return c, None
    raise SinCliente("No hay ningún cliente de descargas: añade uno en Cuenta → Clientes de descarga")
