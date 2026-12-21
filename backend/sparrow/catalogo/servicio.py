"""Servicio de catálogo: fichas, listados y búsqueda en español.

Por qué la búsqueda de Seerr falla en español y qué hace esta distinta:
- TMDB devuelve 0 resultados si el año va dentro del texto («Amelie 2001»)
  o si se añade «temporada 2». Aquí se extraen y el año va como filtro.
- Se buscan películas y series por separado (search/multi mezcla personas
  y corta antes) y, si hay pocos resultados, se repite sin tildes y sin
  artículo inicial.
- Se cruzan los resultados con los alias de la biblioteca (título es-ES,
  original, alternativos y traducciones), así que lo que ya tienes aparece
  aunque escribas el título original, el latino o sin tildes.
- La relevancia se calcula contra título y título original, no se fía
  solo del orden de TMDB.
"""

from __future__ import annotations

import asyncio
import re
from datetime import date, timedelta
from typing import Iterable, Protocol

from .modelos import (
    Alias,
    Pagina,
    Episodio,
    GrupoEpisodios,
    IdsExternos,
    Obra,
    OrigenAlias,
    ResultadoBusqueda,
    Temporada,
    TipoObra,
)
from .normalizar import ARTICULOS, limpiar_espacios, normalizar, quitar_tildes, similitud
from .tmdb import ClienteTMDB, url_imagen

# Idiomas cuyos títulos alternativos/traducciones se guardan como alias.
IDIOMAS_ALIAS = {"es", "en", "ca", "eu", "gl"}
PAISES_ALIAS = {"ES", "MX", "AR", "US", "GB", None, ""}


class RepositorioAlias(Protocol):
    """Índice local de alias de la biblioteca. En producción lo implementa
    el núcleo con catalogo.alias (pg_trgm); aquí hay uno en memoria."""

    async def buscar(self, normalizado: str, tipo: TipoObra | None, limite: int) -> list[tuple[ResultadoBusqueda, str]]:
        """Devuelve (obra, alias que coincide) ordenado por similitud."""
        ...

    async def ids_en_biblioteca(self, claves: Iterable[tuple[TipoObra, int]]) -> set[tuple[TipoObra, int]]:
        ...


class AliasEnMemoria:
    def __init__(self) -> None:
        self._obras: dict[tuple[TipoObra, int], tuple[ResultadoBusqueda, list[Alias]]] = {}

    def agregar(self, obra: Obra) -> None:
        self._obras[(obra.tipo, obra.tmdb_id)] = (resumen_de_obra(obra, en_biblioteca=True), obra.alias)

    async def buscar(self, normalizado, tipo, limite):
        res: list[tuple[float, ResultadoBusqueda, str]] = []
        for (t, _), (resumen, alias) in self._obras.items():
            if tipo and t != tipo:
                continue
            mejor = max(alias, key=lambda a: similitud(normalizado, a.normalizado), default=None)
            if mejor is None:
                continue
            s = similitud(normalizado, mejor.normalizado)
            if s >= 0.6:
                res.append((s, resumen, mejor.titulo))
        res.sort(key=lambda x: -x[0])
        return [(r, a) for _, r, a in res[:limite]]

    async def ids_en_biblioteca(self, claves):
        return {c for c in claves if c in self._obras}


# --- Análisis de la consulta ----------------------------------------------

_RE_ANIO = re.compile(r"[\(\[]?\b(19[0-9]{2}|20[0-9]{2})\b[\)\]]?")
_RE_TEMPORADA = re.compile(
    r"\b(?:temporada|temp|season|serie)\s*\d+\b|\bs\d{1,2}(?:e\d{1,3})?\b|\b\d{1,2}x\d{1,3}\b|\bt\d{1,2}\b",
    re.IGNORECASE,
)


def analizar_consulta(texto: str) -> tuple[str, int | None]:
    """Separa el año y quita «temporada N», «S02», «2x05» del texto."""
    texto = limpiar_espacios(texto)
    anio = None
    candidatos = list(_RE_ANIO.finditer(texto))
    # El año solo cuenta si no es todo el título («1917», «2012»).
    if candidatos:
        m = candidatos[-1]
        resto = limpiar_espacios(texto[: m.start()] + " " + texto[m.end():])
        if resto:
            anio = int(m.group(1))
            texto = resto
    texto = limpiar_espacios(_RE_TEMPORADA.sub(" ", texto)) or texto
    return texto, anio


def variantes_consulta(texto: str) -> list[str]:
    """Variantes para reintentar en TMDB: tal cual, sin tildes, sin artículo."""
    variantes = [texto]
    sin_tildes = quitar_tildes(texto)
    if sin_tildes != texto:
        variantes.append(sin_tildes)
    palabras = sin_tildes.split()
    if len(palabras) > 1 and palabras[0].lower() in ARTICULOS:
        variantes.append(" ".join(palabras[1:]))
    return variantes


# --- Conversión desde TMDB ---------------------------------------------------

def _fecha(valor: str | None) -> date | None:
    try:
        return date.fromisoformat(valor) if valor else None
    except ValueError:
        return None


def _tipo_de(item: dict, por_defecto: TipoObra | None = None) -> TipoObra | None:
    media = item.get("media_type")
    if media == "movie":
        return TipoObra.PELICULA
    if media == "tv":
        return TipoObra.SERIE
    if media is None:
        return por_defecto
    return None  # person, collection...


def resumen_desde_tmdb(item: dict, tipo: TipoObra) -> ResultadoBusqueda:
    pelicula = tipo == TipoObra.PELICULA
    titulo = item.get("title" if pelicula else "name") or ""
    original = item.get("original_title" if pelicula else "original_name") or titulo
    fecha = _fecha(item.get("release_date" if pelicula else "first_air_date"))
    return ResultadoBusqueda(
        tmdb_id=item["id"],
        tipo=tipo,
        titulo=titulo or original,
        titulo_original=original,
        anio=fecha.year if fecha else None,
        sinopsis=item.get("overview") or None,
        poster=url_imagen(item.get("poster_path")),
        fondo=url_imagen(item.get("backdrop_path"), "w1280"),
        popularidad=item.get("popularity") or 0.0,
        nota=item.get("vote_average"),
        anime=es_anime(item),
    )


ANIMACION = 16


def es_anime(item: dict) -> bool:
    """Animación + idioma original japonés (TMDB no tiene género «anime»)."""
    generos = set(item.get("genre_ids") or []) | {g.get("id") for g in item.get("genres") or []}
    return ANIMACION in generos and item.get("original_language") == "ja"


def resumen_de_obra(obra: Obra, en_biblioteca: bool = False) -> ResultadoBusqueda:
    return ResultadoBusqueda(
        tmdb_id=obra.tmdb_id, tipo=obra.tipo, titulo=obra.titulo, titulo_original=obra.titulo_original,
        anio=obra.anio, sinopsis=obra.sinopsis, poster=obra.poster, fondo=obra.fondo,
        popularidad=obra.popularidad, nota=obra.nota, en_biblioteca=en_biblioteca, anime=obra.anime,
    )


def construir_alias(
    titulo: str, original: str, idioma_original: str | None,
    alternativos: list[dict], traducciones: list[dict], pelicula: bool,
) -> list[Alias]:
    vistos: set[str] = set()
    alias: list[Alias] = []

    def add(t: str | None, origen: OrigenAlias, idioma: str | None = None, pais: str | None = None) -> None:
        if not t:
            return
        n = normalizar(t)
        if not n or n in vistos:
            return
        vistos.add(n)
        alias.append(Alias(titulo=t, normalizado=n, idioma=idioma, pais=pais, origen=origen))

    add(titulo, OrigenAlias.ES, "es", "ES")
    add(original, OrigenAlias.ORIGINAL, idioma_original)
    for alt in alternativos:
        pais = alt.get("iso_3166_1")
        if pais in PAISES_ALIAS or alt.get("type") in ("Spanish title", "Título en español"):
            add(alt.get("title"), OrigenAlias.ALTERNATIVO, None, pais)
    for tr in traducciones:
        idioma = tr.get("iso_639_1")
        if idioma not in IDIOMAS_ALIAS:
            continue
        datos = tr.get("data") or {}
        add(datos.get("title" if pelicula else "name"), OrigenAlias.TRADUCCION, idioma, tr.get("iso_3166_1"))
    return alias


def _sinopsis(datos: dict, pelicula: bool) -> str | None:
    """es-ES; si TMDB no la tiene, la de otra traducción española o la inglesa."""
    if datos.get("overview"):
        return datos["overview"]
    trad = (datos.get("translations") or {}).get("translations", [])
    for preferida in (("es", "ES"), ("es", None), ("en", None)):
        for tr in trad:
            if tr.get("iso_639_1") == preferida[0] and (preferida[1] is None or tr.get("iso_3166_1") == preferida[1]):
                if s := (tr.get("data") or {}).get("overview"):
                    return s
    return None


def obra_desde_tmdb(datos: dict, tipo: TipoObra) -> Obra:
    pelicula = tipo == TipoObra.PELICULA
    base = resumen_desde_tmdb(datos, tipo)
    ext = datos.get("external_ids") or {}
    alt_raw = datos.get("alternative_titles") or {}
    alternativos = alt_raw.get("titles" if pelicula else "results", [])
    traducciones = (datos.get("translations") or {}).get("translations", [])
    duracion = datos.get("runtime") if pelicula else next(iter(datos.get("episode_run_time") or []), None)
    obra = Obra(
        tmdb_id=base.tmdb_id, tipo=tipo, titulo=base.titulo, titulo_original=base.titulo_original,
        idioma_original=datos.get("original_language"), anio=base.anio,
        fecha=_fecha(datos.get("release_date" if pelicula else "first_air_date")),
        sinopsis=_sinopsis(datos, pelicula), poster=base.poster, fondo=base.fondo,
        popularidad=base.popularidad, nota=base.nota,
        # La ficha completa trae los géneros detallados en `genres` (la breve
        # usa `genre_ids`): la marca de anime se recalcula aquí desde el
        # detalle, no se hereda del resumen, para que un refresco la corrija.
        generos=[g["name"] for g in datos.get("genres", [])], estado=datos.get("status"), anime=es_anime(datos),
        duracion_min=duracion,
        ids=IdsExternos(imdb=ext.get("imdb_id") or datos.get("imdb_id"), tvdb=ext.get("tvdb_id")),
        alias=construir_alias(base.titulo, base.titulo_original, datos.get("original_language"),
                              alternativos, traducciones, pelicula),
    )
    if not pelicula:
        obra.temporadas = [
            Temporada(numero=t["season_number"], nombre=t.get("name"), sinopsis=t.get("overview") or None,
                      fecha_emision=_fecha(t.get("air_date")), num_episodios=t.get("episode_count") or 0,
                      poster=url_imagen(t.get("poster_path")))
            for t in datos.get("seasons", [])
        ]
        obra.grupos_episodios = [
            GrupoEpisodios(id=g["id"], nombre=g.get("name", ""), tipo=g.get("type", 0),
                           num_episodios=g.get("episode_count") or 0)
            for g in (datos.get("episode_groups") or {}).get("results", [])
        ]
    return obra


def temporada_desde_tmdb(datos: dict) -> Temporada:
    eps = [
        Episodio(temporada=e.get("season_number", datos.get("season_number", 0)), numero=e["episode_number"],
                 titulo=e.get("name") or None, sinopsis=e.get("overview") or None,
                 fecha_emision=_fecha(e.get("air_date")), duracion_min=e.get("runtime"),
                 imagen=url_imagen(e.get("still_path"), "w300"))
        for e in datos.get("episodes", [])
    ]
    return Temporada(numero=datos.get("season_number", 0), nombre=datos.get("name"),
                     sinopsis=datos.get("overview") or None, fecha_emision=_fecha(datos.get("air_date")),
                     num_episodios=len(eps), poster=url_imagen(datos.get("poster_path")), episodios=eps)


_RX_ESPECIALES = re.compile(r"special|especial|extra|ova|omake", re.IGNORECASE)
_RX_NUM_GRUPO = re.compile(r"(?:season|temporada|part|parte|cour|s)\s*(\d{1,3})", re.IGNORECASE)


def numero_de_grupo(nombre: str, orden: int) -> int:
    if _RX_ESPECIALES.search(nombre):
        return 0
    if m := _RX_NUM_GRUPO.search(nombre):
        return int(m.group(1))
    return orden


# --- Servicio ----------------------------------------------------------------

def _params_series_en_emision() -> dict:
    """Series con episodio en los últimos 7 días y visibles en España."""
    hoy = date.today()
    return {
        "watch_region": "ES",
        "with_watch_monetization_types": "flatrate|free|rent|buy|ads",
        "sort_by": "popularity.desc",
        "air_date.gte": (hoy - timedelta(days=7)).isoformat(),
        "air_date.lte": hoy.isoformat(),
        "timezone": "Europe/Madrid",
    }


def _params_series_hoy() -> dict:
    hoy = date.today().isoformat()
    return {
        "watch_region": "ES",
        "with_watch_monetization_types": "flatrate|free|rent|buy|ads",
        "sort_by": "popularity.desc",
        "air_date.gte": hoy,
        "air_date.lte": hoy,
        "timezone": "Europe/Madrid",
    }


LISTADOS = {
    # clave: (ruta TMDB, tipo, params extra | callable que los calcula)
    # Las secciones de series van por /discover/tv con watch_region=ES:
    # /tv/popular y /tv/on_the_air son listas globales (de ahí salían las
    # series turcas en portada); discover con región da lo que se emite y
    # se puede ver en España, como las de películas con region=ES.
    "cines": ("/movie/now_playing", TipoObra.PELICULA, {"region": "ES"}),
    "proximamente": ("/movie/upcoming", TipoObra.PELICULA, {"region": "ES"}),
    "peliculas_populares": ("/movie/popular", TipoObra.PELICULA, {"region": "ES"}),
    "series_en_emision": ("/discover/tv", TipoObra.SERIE, _params_series_en_emision),
    "series_hoy": ("/discover/tv", TipoObra.SERIE, _params_series_hoy),
    "series_populares": ("/discover/tv", TipoObra.SERIE, {
        "watch_region": "ES",
        "with_watch_monetization_types": "flatrate|free|rent|buy|ads",
        "sort_by": "popularity.desc",
        "vote_count.gte": 20,
    }),
}


class Catalogo:
    def __init__(self, tmdb: ClienteTMDB, repo: RepositorioAlias | None = None):
        self.tmdb = tmdb
        self.repo = repo or AliasEnMemoria()

    # Fichas
    async def pelicula(self, tmdb_id: int) -> Obra:
        return obra_desde_tmdb(await self.tmdb.pelicula(tmdb_id), TipoObra.PELICULA)

    async def serie(self, tmdb_id: int) -> Obra:
        return obra_desde_tmdb(await self.tmdb.serie(tmdb_id), TipoObra.SERIE)

    async def obra(self, tipo: TipoObra, tmdb_id: int) -> Obra:
        return await (self.pelicula(tmdb_id) if tipo == TipoObra.PELICULA else self.serie(tmdb_id))

    async def temporada(self, tmdb_id: int, numero: int) -> Temporada:
        return temporada_desde_tmdb(await self.tmdb.temporada(tmdb_id, numero))

    async def episodios_por_grupo(self, grupo_id: str) -> list[Episodio]:
        """Episodios en el orden de un episode group de TMDB.

        `temporada` = temporada del grupo (número sacado del nombre «Season 2» /
        «Temporada 2»; «Specials»/«Especiales» = 0; si no, su orden),
        `numero` = posición dentro del grupo, `absoluto` = posición global sin
        especiales, `tmdb_temporada`/`tmdb_numero` = episodio TMDB real."""
        datos = await self.tmdb.grupo_episodios(grupo_id)
        res: list[Episodio] = []
        absoluto = 0
        for g in sorted(datos.get("groups", []), key=lambda g: g.get("order", 0)):
            num = numero_de_grupo(g.get("name", ""), g.get("order", 0))
            for i, e in enumerate(sorted(g.get("episodes", []), key=lambda e: e.get("order", 0))):
                if num > 0:
                    absoluto += 1
                res.append(Episodio(temporada=num, numero=i + 1, absoluto=absoluto if num > 0 else None,
                                    titulo=e.get("name"), fecha_emision=_fecha(e.get("air_date")),
                                    tmdb_temporada=e.get("season_number"), tmdb_numero=e.get("episode_number")))
        return res

    # Listados
    async def tendencias(self, tipo: TipoObra | None = None, ventana: str = "week", pagina: int = 1) -> Pagina:
        media = {None: "all", TipoObra.PELICULA: "movie", TipoObra.SERIE: "tv"}[tipo]
        datos = await self.tmdb.tendencias(media, ventana, pagina)
        por_defecto = tipo
        res = [resumen_desde_tmdb(i, t) for i in datos.get("results", []) if (t := _tipo_de(i, por_defecto))]
        return Pagina(items=await self._marcar_biblioteca(res), pagina=pagina,
                      total_paginas=min(datos.get("total_pages") or 1, 500), total=datos.get("total_results") or len(res))

    async def listado(self, clave: str, pagina: int = 1) -> Pagina:
        ruta, tipo, extra = LISTADOS[clave]
        if callable(extra):
            extra = extra()
        datos = await self.tmdb.listado(ruta, pagina, **extra)
        res = [resumen_desde_tmdb(i, tipo) for i in datos.get("results", [])]
        return Pagina(items=await self._marcar_biblioteca(res), pagina=pagina,
                      total_paginas=min(datos.get("total_pages") or 1, 500), total=datos.get("total_results") or len(res))

    # Búsqueda
    async def buscar(self, texto: str, tipo: TipoObra | None = None, anio: int | None = None,
                     limite: int = 20) -> list[ResultadoBusqueda]:
        limpio, anio_texto = analizar_consulta(texto)
        anio = anio or anio_texto
        if not limpio:
            return []
        norm = normalizar(limpio)
        tipos = [tipo] if tipo else [TipoObra.PELICULA, TipoObra.SERIE]

        locales = await self.repo.buscar(norm, tipo, limite)
        remotos = await self._buscar_tmdb(limpio, tipos, anio)

        combinados: dict[tuple[TipoObra, int], ResultadoBusqueda] = {}
        for pos, r in enumerate(remotos):
            r.puntuacion = self._puntuar(norm, r, anio, pos)
            combinados[(r.tipo, r.tmdb_id)] = r
        for r, alias in locales:
            s = similitud(norm, normalizar(alias))
            r = r.model_copy()
            r.en_biblioteca = True
            r.coincide_con = alias
            # Lo que ya tienes, con coincidencia clara, va primero.
            r.puntuacion = round(s * 100 + 15 + (10 if anio and r.anio and abs(r.anio - anio) <= 1 else 0), 2)
            previo = combinados.get((r.tipo, r.tmdb_id))
            if previo is None or previo.puntuacion < r.puntuacion:
                combinados[(r.tipo, r.tmdb_id)] = r
        res = await self._marcar_biblioteca(list(combinados.values()))
        res.sort(key=lambda r: (-r.puntuacion, -r.popularidad))
        return res[:limite]

    async def _buscar_tmdb(self, texto: str, tipos: list[TipoObra], anio: int | None) -> list[ResultadoBusqueda]:
        vistos: dict[tuple[TipoObra, int], ResultadoBusqueda] = {}
        for variante in variantes_consulta(texto):
            peticiones = [
                self.tmdb.buscar("movie" if t == TipoObra.PELICULA else "tv", variante, anio) for t in tipos
            ]
            for t, datos in zip(tipos, await asyncio.gather(*peticiones)):
                for item in datos.get("results", []):
                    vistos.setdefault((t, item["id"]), resumen_desde_tmdb(item, t))
            if len(vistos) >= 5:
                break
        if not vistos and anio:
            # El año del usuario puede estar mal (estreno en ES vs. original).
            return await self._buscar_tmdb(texto, tipos, None)
        return list(vistos.values())

    @staticmethod
    def _puntuar(norm: str, r: ResultadoBusqueda, anio: int | None, pos: int) -> float:
        s = max(similitud(norm, normalizar(r.titulo)), similitud(norm, normalizar(r.titulo_original)))
        if s == similitud(norm, normalizar(r.titulo_original)) and r.titulo_original != r.titulo:
            r.coincide_con = r.titulo_original
        puntos = s * 100
        if anio and r.anio:
            puntos += 10 if abs(r.anio - anio) <= 1 else -15
        puntos += min(r.popularidad, 100) / 20  # hasta +5
        puntos -= min(pos, 20) * 0.25           # el orden de TMDB pesa poco
        return round(puntos, 2)

    async def _marcar_biblioteca(self, res: list[ResultadoBusqueda]) -> list[ResultadoBusqueda]:
        presentes = await self.repo.ids_en_biblioteca((r.tipo, r.tmdb_id) for r in res)
        for r in res:
            if (r.tipo, r.tmdb_id) in presentes:
                r.en_biblioteca = True
        return res

    # Migración desde Sonarr/Radarr
    async def resolver_externo(self, *, tvdb: int | None = None, imdb: str | None = None) -> ResultadoBusqueda | None:
        """TVDB/IMDb → TMDB con /find. Devuelve None si TMDB no tiene el enlace
        (ese caso va al informe de revisión, no se adivina)."""
        if tvdb:
            datos = await self.tmdb.buscar_externo(str(tvdb), "tvdb_id")
            if datos.get("tv_results"):
                return resumen_desde_tmdb(datos["tv_results"][0], TipoObra.SERIE)
        if imdb:
            datos = await self.tmdb.buscar_externo(imdb, "imdb_id")
            if datos.get("movie_results"):
                return resumen_desde_tmdb(datos["movie_results"][0], TipoObra.PELICULA)
            if datos.get("tv_results"):
                return resumen_desde_tmdb(datos["tv_results"][0], TipoObra.SERIE)
        return None
