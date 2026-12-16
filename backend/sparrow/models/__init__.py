"""Todas las tablas. Importar este paquete registra los modelos en Base.metadata."""
from sparrow.models.acceso import IntentoLogin, Sesion, Token, Usuario
from sparrow.models.decision import Perfil, Release
from sparrow.models.catalogo import Alias, Episodio, Obra, Temporada
from sparrow.models.indexadores import Indexador, Llamada, Presupuesto
from sparrow.models.peticiones import Peticion, PeticionEpisodio, PeticionTemporada
from sparrow.models.descargas import Cliente, Descarga
from sparrow.models.biblioteca import Fichero, Subtitulo
from sparrow.models.sistema import Ajuste, Evento, Trabajo

ESQUEMAS = (
    "acceso", "catalogo", "peticiones", "decision", "indexadores", "descargas", "biblioteca", "subtitulos", "sistema",
)

__all__ = [
    "ESQUEMAS", "Ajuste", "Alias", "Cliente", "Descarga", "Episodio", "Evento", "Fichero", "Indexador", "IntentoLogin", "Llamada",
    "Obra", "Perfil", "Peticion", "PeticionEpisodio", "PeticionTemporada", "Presupuesto", "Release", "Sesion", "Subtitulo", "Temporada",
    "Token", "Trabajo", "Usuario",
]
