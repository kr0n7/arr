"""Contrato común de los adaptadores de indexador."""
from __future__ import annotations

import abc

from .http import ClienteIndexador
from .modelos import ConfigIndexador, Consulta, Origen, ReleaseIndexador


class ErrorIndexador(Exception):
    pass


class ErrorLogin(ErrorIndexador):
    pass


class Descarga:
    """Lo que se envía a Transmission: un .torrent (bytes) o un magnet."""

    def __init__(self, torrent: bytes | None = None, magnet: str | None = None):
        if not torrent and not magnet:
            raise ValueError("Descarga vacía")
        self.torrent = torrent
        self.magnet = magnet


class Adaptador(abc.ABC):
    tipo: str = ""
    admite_rss: bool = True
    admite_ids: bool = False  # tmdb/imdb/tvdb en la consulta

    def __init__(self, cfg: ConfigIndexador, cliente: ClienteIndexador) -> None:
        self.cfg = cfg
        self.cliente = cliente

    @abc.abstractmethod
    async def buscar(self, consulta: Consulta) -> list[ReleaseIndexador]: ...

    async def rss(self) -> list[ReleaseIndexador]:
        """Lo último publicado: búsqueda vacía con origen rss (como Prowlarr)."""
        return await self.buscar(Consulta(origen=Origen.RSS))

    @abc.abstractmethod
    async def descargar(self, release: ReleaseIndexador, origen: Origen) -> Descarga: ...

    @abc.abstractmethod
    async def probar(self) -> str:
        """Comprueba credenciales/sesión con el mínimo de peticiones. Devuelve un resumen."""
