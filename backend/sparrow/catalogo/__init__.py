"""Catálogo único TMDB es-ES, búsqueda en español y parser de releases."""

from .emparejar import Emparejamiento, consultas_texto, emparejar, filtrar_releases
from .modelos import Alias, Episodio, Obra, OrigenAlias, ResultadoBusqueda, Temporada, TipoObra
from .normalizar import normalizar, similitud
from .parser import ReleaseInfo, parsear_release

__all__ = [
    "Alias", "Emparejamiento", "Episodio", "Obra", "OrigenAlias", "ReleaseInfo", "ResultadoBusqueda",
    "Temporada", "TipoObra", "consultas_texto", "emparejar", "filtrar_releases", "normalizar",
    "parsear_release", "similitud",
]
