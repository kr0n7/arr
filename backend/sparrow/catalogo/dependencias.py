"""Clientes únicos por proceso (comparten caché y limitador)."""

from __future__ import annotations

from functools import lru_cache

from sparrow.secretos import existe, secreto

from .anilist import ClienteAniList
from .servicio import AliasEnMemoria, Catalogo
from .tmdb import ClienteTMDB
from .tvdb import ClienteTVDB
from .tvmaze import ClienteTVmaze


@lru_cache(maxsize=1)
def cliente_tmdb() -> ClienteTMDB:
    return ClienteTMDB(secreto("tmdb.token"))


@lru_cache(maxsize=1)
def cliente_tvdb() -> ClienteTVDB | None:
    """None si no hay clave de TVDB: se usa el grupo «Seasons» de TMDB o el mapa manual."""
    if not existe("tvdb.apikey"):
        return None
    return ClienteTVDB(secreto("tvdb.apikey"), secreto("tvdb.pin") if existe("tvdb.pin") else None)


@lru_cache(maxsize=1)
def cliente_anilist() -> ClienteAniList:
    """AniList no pide clave: un cliente único, como el de TMDB."""
    return ClienteAniList()


@lru_cache(maxsize=1)
def cliente_tvmaze() -> ClienteTVmaze:
    """TVmaze tampoco pide clave: datos de emisión de series."""
    return ClienteTVmaze()


def catalogo_global() -> Catalogo:
    """Catálogo sin índice de biblioteca (para trabajos)."""
    return Catalogo(cliente_tmdb(), AliasEnMemoria())
