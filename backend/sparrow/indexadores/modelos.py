"""Modelos de datos del módulo de indexadores.

Las tablas viven en sparrow.models (núcleo); aquí solo hay vistas planas.
"""
from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime


class PerfilHuella(str, enum.Enum):
    AUTOMATISMO = "automatismo"  # idéntico a Prowlarr
    USUARIO = "usuario"  # cabeceras de navegador y ritmo conservador
    IDENTIFICADO = "identificado"  # se identifica como Sparrow, poco ruido (sin RSS, caché)


class TipoLlamada(str, enum.Enum):
    """Valores de indexadores.llamada.tipo (API.md §4)."""

    CONSULTA = "consulta"
    RSS = "rss"
    GRAB = "grab"
    LOGIN = "login"
    PRUEBA = "prueba"


class Origen(str, enum.Enum):
    RSS = "rss"
    BUSQUEDA = "busqueda"
    PETICION = "peticion"
    MANUAL = "manual"


@dataclass
class ConfigIndexador:
    """Vista plana de indexadores.indexador + sus secretos, para los adaptadores."""

    id: int
    nombre: str
    tipo: str  # 'hdolimpo' | 'puntotorrent' | 'manual'
    url_base: str
    perfil: PerfilHuella = PerfilHuella.AUTOMATISMO
    ajustes: dict = field(default_factory=dict)  # jsonb, nada secreto
    cabeceras: dict[str, str] = field(default_factory=dict)  # solo perfil usuario
    secretos: dict[str, str] = field(default_factory=dict)  # sección del TOML


@dataclass
class Consulta:
    """Lo que el motor pide a un indexador."""

    texto: str = ""
    tmdb_id: int | None = None
    imdb_id: str | None = None  # 'tt0123456'
    tvdb_id: int | None = None
    temporada: int | None = None
    episodio: int | None = None
    categorias: list[str] = field(default_factory=list)  # ids del tracker
    origen: Origen = Origen.BUSQUEDA
    prueba: bool = False  # se registra como tipo 'prueba'

    @property
    def tipo_llamada(self) -> "TipoLlamada":
        if self.prueba:
            return TipoLlamada.PRUEBA
        return TipoLlamada.RSS if self.origen == Origen.RSS else TipoLlamada.CONSULTA


@dataclass
class ReleaseIndexador:
    """Un resultado tal cual lo devuelve el tracker (sin parsear)."""

    indexador_id: int
    titulo: str
    enlace_descarga: str
    enlace_detalles: str | None = None
    tamano: int | None = None  # bytes
    seeders: int | None = None
    leechers: int | None = None
    grabs: int | None = None
    fecha: datetime | None = None
    categoria: str | None = None
    tmdb_id: int | None = None
    imdb_id: str | None = None
    tvdb_id: int | None = None
    factor_descarga: float = 1.0  # 0 = freeleech
    factor_subida: float = 1.0
    seed_minimo_segundos: int | None = None
    num_ficheros: int | None = None
    magnet: str | None = None
