"""Todas las tablas. Importar este paquete registra los modelos en Base.metadata."""
from ecoarr.models.acceso import IntentoLogin, Sesion, Token, Usuario
from ecoarr.models.decision import Perfil, Release
from ecoarr.models.catalogo import Alias, Episodio, Obra, Temporada
from ecoarr.models.indexadores import Indexador, Llamada, Presupuesto
from ecoarr.models.peticiones import Peticion, PeticionEpisodio, PeticionTemporada
from ecoarr.models.descargas import ClienteDescarga, Descarga
from ecoarr.models.biblioteca import Fichero, Subtitulo
from ecoarr.models.sistema import Ajuste, Evento, Trabajo

ESQUEMAS = (
    "acceso", "catalogo", "peticiones", "decision", "indexadores", "descargas", "biblioteca", "subtitulos", "sistema",
)

__all__ = [
    "ClienteDescarga",
    "ESQUEMAS", "Ajuste", "Alias", "Descarga", "Episodio", "Evento", "Fichero", "Indexador", "IntentoLogin", "Llamada",
    "Obra", "Perfil", "Peticion", "PeticionEpisodio", "PeticionTemporada", "Presupuesto", "Release", "Sesion", "Subtitulo", "Temporada",
    "Token", "Trabajo", "Usuario",
]
