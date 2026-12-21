"""Modelos del catálogo. Un único catálogo: TMDB.

Los ids de IMDb y TVDB se guardan solo como datos externos (para
indexadores que los acepten y para migrar desde Sonarr), nunca como clave.
Mapeo a PostgreSQL: Obra → catalogo.obra, Alias → catalogo.alias,
Temporada → catalogo.temporada, Episodio → catalogo.episodio.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field


class TipoObra(StrEnum):
    PELICULA = "pelicula"
    SERIE = "serie"


class OrigenAlias(StrEnum):
    # Valores de catalogo.alias.origen (docs/API.md §4)
    ES = "tmdb_titulo"                # título es-ES de TMDB
    ORIGINAL = "tmdb_original"        # título original
    ALTERNATIVO = "tmdb_alternativo"  # alternative_titles de TMDB
    TRADUCCION = "tmdb_traduccion"    # translations de TMDB
    MANUAL = "manual"                 # añadido por el usuario


class Alias(BaseModel):
    titulo: str
    normalizado: str
    idioma: str | None = None  # ISO 639-1
    pais: str | None = None    # ISO 3166-1
    origen: OrigenAlias


class IdsExternos(BaseModel):
    imdb: str | None = None
    tvdb: int | None = None
    anilist: int | None = None  # solo anime: lo pone la resolución con AniList


class Episodio(BaseModel):
    temporada: int
    numero: int
    absoluto: int | None = None
    titulo: str | None = None
    sinopsis: str | None = None
    fecha_emision: date | None = None
    duracion_min: int | None = None
    imagen: str | None = None
    # Solo en episodios de un episode group: el episodio TMDB real al que apunta.
    tmdb_temporada: int | None = None
    tmdb_numero: int | None = None


class Temporada(BaseModel):
    numero: int
    nombre: str | None = None
    sinopsis: str | None = None
    fecha_emision: date | None = None
    num_episodios: int = 0
    poster: str | None = None
    episodios: list[Episodio] = Field(default_factory=list)


class Obra(BaseModel):
    tmdb_id: int
    tipo: TipoObra
    titulo: str
    titulo_original: str
    idioma_original: str | None = None
    anio: int | None = None
    fecha: date | None = None
    sinopsis: str | None = None
    poster: str | None = None
    fondo: str | None = None
    popularidad: float = 0.0
    nota: float | None = None
    generos: list[str] = Field(default_factory=list)
    estado: str | None = None          # estado TMDB (Released, Returning Series, Ended...)
    anime: bool = False
    duracion_min: int | None = None
    ids: IdsExternos = Field(default_factory=IdsExternos)
    alias: list[Alias] = Field(default_factory=list)
    temporadas: list[Temporada] = Field(default_factory=list)  # solo series, sin episodios
    grupos_episodios: list[GrupoEpisodios] = Field(default_factory=list)


class GrupoEpisodios(BaseModel):
    """Orden alternativo de TMDB (episode groups): absoluto, DVD, etc."""

    id: str
    nombre: str
    tipo: int  # 1 emisión, 2 absoluto, 3 DVD, 4 digital, 5 arco, 6 producción, 7 TV
    num_episodios: int = 0


class ResultadoBusqueda(BaseModel):
    """Resultado ligero de búsqueda o listados (sin alias completos)."""

    tmdb_id: int
    tipo: TipoObra
    titulo: str
    titulo_original: str
    anio: int | None = None
    sinopsis: str | None = None
    poster: str | None = None
    fondo: str | None = None
    popularidad: float = 0.0
    nota: float | None = None
    anime: bool = False
    en_biblioteca: bool = False
    obra_id: int | None = None
    estado: str = "no_disponible"  # no_disponible | pedido | descargando | parcial | disponible
    # Detalle del estado (solo series en la biblioteca; ver catalogo/estado.py).
    en_emision: bool = False
    faltan_emitidos: int = 0
    proximo_episodio_fecha: date | None = None
    puntuacion: float = 0.0  # relevancia calculada por la búsqueda
    coincide_con: str | None = None  # alias que ha dado la coincidencia
    motivo: str | None = None  # por qué se recomienda (solo secciones de recomendaciones)
    # Cruce por título con la biblioteca (recomendaciones): TMDB da un id
    # distinto a cada edición, así que una obra puede casar por título con
    # otra edición suya aunque el tmdb_id no coincida.
    otra_edicion_anio: int | None = None  # ya tienes otra edición, la de este año
    completar_tmdb_id: int | None = None  # «parcial» casada por título: la obra tuya a completar
    faltan_temporadas: list[int] = Field(default_factory=list)  # temporadas con emitidos sin fichero


class Pagina(BaseModel):
    """Página de un listado TMDB (20 por página, máx. 500 páginas)."""

    items: list[ResultadoBusqueda]
    pagina: int = 1
    total_paginas: int = 1
    total: int = 0


Obra.model_rebuild()
