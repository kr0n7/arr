"""Instancia única del cliente TMDB por proceso (comparte caché y limitador)."""

from __future__ import annotations

from functools import lru_cache

from ecoarr.secretos import secreto

from .servicio import AliasEnMemoria, Catalogo
from .tmdb import ClienteTMDB


@lru_cache(maxsize=1)
def cliente_tmdb() -> ClienteTMDB:
    return ClienteTMDB(secreto("tmdb.token"))


def catalogo_global() -> Catalogo:
    """Catálogo sin índice de biblioteca (para trabajos)."""
    return Catalogo(cliente_tmdb(), AliasEnMemoria())
