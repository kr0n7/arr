"""Clientes de descargas (torrent): interfaz común, tipos y fábrica.

Cada cliente dado de alta es una fila de descargas.cliente (como los indexadores):
tipo, URL, sección de secretos con las credenciales y ajustes no secretos
(carpetas, etiquetas por tipo de obra y mapeo de rutas cliente -> Sparrow).
Para añadir otro cliente basta con implementar `ClienteTorrent` y registrarlo en TIPOS.
"""
from __future__ import annotations

import hashlib
import re
from base64 import b32decode
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

ETIQUETA = "sparrow"
# Etiquetas que marcan un torrent como añadido por esta app (incluye la del nombre anterior).
ETIQUETAS_PROPIAS = (ETIQUETA, "ecoarr")


class ErrorCliente(Exception):
    """Fallo hablando con el cliente de descargas (credenciales, red, respuesta inesperada)."""


@dataclass
class Torrent:
    id: int | str
    hash: str
    nombre: str
    estado: str  # parado | verificando | en_cola | descargando | en_cola_seed | sembrando | desconocido
    progreso: float
    ratio: float
    segundos_seed: int
    carpeta: str  # carpeta de descarga tal como la ve el cliente
    etiquetas: list[str] = field(default_factory=list)
    error: str | None = None
    terminado: bool = False  # 100 % descargado
    ficheros: list[dict] = field(default_factory=list)  # [{nombre, tamano}]


class ClienteTorrent(Protocol):
    async def version(self) -> str: ...

    async def anadir(self, *, torrent: bytes | None = None, magnet: str | None = None,
                     carpeta: str | None = None, etiquetas: list[str] | None = None) -> tuple[str, bool]:
        """Devuelve (hash en minúsculas, ya_existia)."""
        ...

    async def torrents(self, hashes: list[str] | None = None) -> list[Torrent]: ...

    async def quitar(self, hash_: str, borrar_datos: bool) -> None: ...

    async def cerrar(self) -> None: ...


@dataclass
class TipoCliente:
    tipo: str
    nombre: str
    url_ejemplo: str
    claves: list[str]  # claves de su sección en el fichero de secretos


TIPOS: dict[str, TipoCliente] = {
    "transmission": TipoCliente("transmission", "Transmission (RPC)", "http://localhost:9091/transmission/rpc",
                                ["usuario", "password"]),
    "qbittorrent": TipoCliente("qbittorrent", "qBittorrent (Web API v2)", "http://localhost:8080",
                               ["usuario", "password"]),
}


def construir(tipo: str, url: str, usuario: str | None, password: str | None,
              transporte: httpx.AsyncBaseTransport | None = None) -> ClienteTorrent:
    if tipo == "transmission":
        from .transmission import Transmission

        return Transmission(url, usuario, password, transporte=transporte)
    if tipo == "qbittorrent":
        from .qbittorrent import QBittorrent

        return QBittorrent(url, usuario, password, transporte=transporte)
    raise ErrorCliente(f"tipo de cliente desconocido: {tipo}")


# ---------- info-hash ----------
def _bdecode_fin(d: bytes, i: int) -> int:
    """Posición tras el valor bencode que empieza en `i`."""
    c = d[i:i + 1]
    if c == b"i":
        return d.index(b"e", i) + 1
    if c in (b"l", b"d"):
        i += 1
        while d[i:i + 1] != b"e":
            i = _bdecode_fin(d, i)
        return i + 1
    if c.isdigit():
        dos = d.index(b":", i)
        return dos + 1 + int(d[i:dos])
    raise ValueError("bencode no válido")


def info_hash(torrent: bytes) -> str:
    """SHA-1 (hex) del diccionario `info` de un .torrent."""
    if torrent[:1] != b"d":
        raise ValueError("no es un .torrent")
    i = 1
    while torrent[i:i + 1] != b"e":
        fin_clave = _bdecode_fin(torrent, i)
        dos = torrent.index(b":", i)
        clave = torrent[dos + 1:fin_clave]
        fin_valor = _bdecode_fin(torrent, fin_clave)
        if clave == b"info":
            return hashlib.sha1(torrent[fin_clave:fin_valor]).hexdigest()
        i = fin_valor
    raise ValueError("el .torrent no tiene info")


RE_BTIH = re.compile(r"xt=urn:btih:([0-9a-zA-Z]+)")


def hash_magnet(magnet: str) -> str:
    m = RE_BTIH.search(magnet)
    if not m:
        raise ValueError("magnet sin btih")
    h = m.group(1)
    if len(h) == 32:  # base32
        return b32decode(h.upper()).hex()
    return h.lower()


def credenciales(secciones: dict[str, Any], ajustes: dict) -> tuple[str | None, str | None]:
    """(usuario, password): la sección de secretos manda; el usuario puede ir en ajustes."""
    usuario = secciones.get("usuario") or ajustes.get("usuario")
    password = secciones.get("password")
    return (str(usuario) if usuario else None), (str(password) if password is not None else None)
