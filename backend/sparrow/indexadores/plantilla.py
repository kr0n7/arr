"""Plantilla de indexador web (HTML): qué pedir y cómo leer la respuesta.

Es un subconjunto de las definiciones Cardigann de Prowlarr, en español y en
JSON, para que un indexador se pueda definir a mano desde la web. La plantilla
va en indexadores.indexador.ajustes["plantilla"]; usuario, contraseña o cookie
van en el fichero de secretos (sección indexador.secreto_ref).

Marcadores admitidos en valores: {texto}, {usuario}, {password}, {url_base}.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Campo(BaseModel):
    selector: str | None = None  # CSS relativo a la fila; None = la fila
    atributo: str | None = None  # p. ej. 'href'; None = texto
    reemplazos: list[tuple[str, str]] = Field(default_factory=list)  # literal -> literal
    regex: list[tuple[str, str]] = Field(default_factory=list)  # (patrón, reemplazo) estilo Python
    parametro_url: str | None = None  # extrae ?param= del valor (filtro querystring)
    opcional: bool = False


class Casos(BaseModel):
    """Valor según qué selector exista en la fila (p. ej. iconos de freeleech)."""

    casos: list[tuple[str, float]] = Field(default_factory=list)
    defecto: float = 1.0


class PruebaSesion(BaseModel):
    ruta: str
    selector: str  # si existe en la página, la sesión vale


class Login(BaseModel):
    # cookie: la de tu navegador, pegada en secretos (recomendado en perfil usuario)
    # post: POST directo de los campos (Cardigann method: post)
    # formulario: GET del formulario, se copian sus campos y se envía (method: form)
    modo: Literal["ninguno", "cookie", "post", "formulario"] = "ninguno"
    ruta: str | None = None
    selector_formulario: str = "form"
    campos: dict[str, str] = Field(default_factory=dict)
    selector_error: str | None = None
    prueba: PruebaSesion | None = None


class Categorias(BaseModel):
    # repetir: un par por categoría, p. ej. clave 'c{id}' valor '1' -> c1=1&c3=1
    # unir: un solo parámetro, p. ej. clave 'category', separador ';' -> category=40;48;
    modo: Literal["repetir", "unir"] = "unir"
    clave: str = "category"
    valor: str = "1"
    separador: str = ";"
    terminar_con_separador: bool = True
    por_tipo: dict[str, list[str]] = Field(default_factory=dict)  # 'pelicula'|'serie' -> ids


class Busqueda(BaseModel):
    ruta: str
    metodo: Literal["get", "post"] = "get"
    # Orden exacto de los parámetros; los de valor vacío se omiten (como Cardigann).
    parametros: list[tuple[str, str]] = Field(default_factory=list)
    posicion_categorias: int = 0  # índice en `parametros` donde van las categorías
    filtros_texto: list[tuple[str, str]] = Field(default_factory=list)  # regex sobre {texto}
    texto_episodio: bool = True  # añade S01E02 al texto (EpisodeSearchString)


class Ritmo(BaseModel):
    rss: bool = True  # False: solo búsquedas bajo demanda (peticiones)
    cache_minutos: int = 0  # reutiliza resultados de la misma búsqueda
    max_paginas: int = 1


class Plantilla(BaseModel):
    nombre: str
    login: Login = Field(default_factory=Login)
    busqueda: Busqueda
    categorias: Categorias = Field(default_factory=Categorias)
    filas: str
    titulo: Campo
    titulo_extra: Campo | None = None  # se añade entre corchetes (p. ej. el fansub)
    descarga: Campo
    detalles: Campo | None = None
    tamano: Campo | None = None
    seeders: Campo | None = None
    leechers: Campo | None = None
    grabs: Campo | None = None
    categoria: Campo | None = None
    fecha: Campo | None = None
    formato_fecha: str | None = None  # strptime, o 'hace' para "hace 3 horas"
    zona_fecha: str = "+00:00"
    factor_descarga: Casos | None = None
    factor_subida: Casos | None = None
    seed_minimo_segundos: int | None = None
    ritmo: Ritmo = Field(default_factory=Ritmo)
