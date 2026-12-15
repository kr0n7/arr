# Catálogo TMDB, búsqueda en español y parser de releases

Módulo `backend/ecoarr/catalogo/`. Un solo catálogo: TMDB en es-ES, para películas y series.
IMDb y TVDB solo se guardan como ids externos (`obra.ids_externos`), nunca como clave.

## Qué arregla respecto a Seerr/Sonarr/Radarr

| Problema hoy | Cómo se resuelve aquí |
|---|---|
| Sonarr usa TVDB y Seerr/Radarr TMDB: la traducción de ids falla o cae en otra serie | Todo es TMDB. TVDB solo se usa una vez, en la migración (`resolver_externo` con `/find`); si TMDB no tiene el enlace, va al informe, no se adivina |
| Seerr en inglés y sin región | `language=es-ES` y `region=ES` en todas las llamadas; listados de cines/estrenos de España |
| «Amelie 2001» o «La casa de papel temporada 2» devuelven 0 resultados en TMDB | `analizar_consulta` saca el año (va como filtro) y quita «temporada N», «S02», «2x05». Si el año no da nada, se repite sin año |
| Sin tildes o con artículo no encuentra | Variantes: tal cual, sin tildes, sin artículo inicial |
| Solo se compara con un título | Alias por obra: es-ES, original, alternativos (ES, MX, AR, US, GB) y traducciones (es, en, ca, eu, gl). Lo que ya está en la biblioteca aparece aunque se busque por cualquier alias |
| Sinopsis vacía en español | Respaldo: otra traducción española y, si no hay, la inglesa |
| Parser de la scene inglesa | Parser propio para nombres españoles (abajo) |
| Numeración TMDB vs TVDB (anime, Ranma ½) | `orden_episodios`: `emision`, `absoluto` (episode group absoluto de TMDB o secuencial) o `grupo:<id>` |

## API (`/api/v1/catalogo`, ámbito `lectura`)

| Ruta | Respuesta |
|---|---|
| `GET /catalogo/buscar?q=&tipo=&anio=&limite=20` | `{"items": [ResultadoBusqueda], "total", "limite", "desplazamiento"}` |
| `GET /catalogo/tendencias?tipo=&ventana=day\|week&pagina=1` | `Pagina` |
| `GET /catalogo/listados` | claves: `cines`, `proximamente`, `peliculas_populares`, `series_en_emision`, `series_hoy`, `series_populares` |
| `GET /catalogo/listados/{clave}?pagina=1` | `Pagina` |
| `GET /catalogo/{pelicula\|serie}/{tmdb_id}` | `Obra` con alias, temporadas (sin episodios) y grupos de episodios |
| `GET /catalogo/serie/{tmdb_id}/temporada/{n}` | `Temporada` con episodios |
| `GET /catalogo/parsear?nombre=` | `ReleaseInfo` (depuración) |

`ResultadoBusqueda`: `tmdb_id, tipo, titulo, titulo_original, anio, sinopsis, poster, fondo, popularidad, nota, en_biblioteca, puntuacion, coincide_con`.
`Pagina`: `items, pagina, total_paginas, total` (TMDB pagina de 20 en 20).
Imágenes: URL completa de `image.tmdb.org` (`w500` pósters, `w1280` fondos, `w300` episodios).

## Trabajo de cola

`catalogo.actualizar_obra` `{"obra_id"}`: refresca ficha y alias (los manuales se conservan), crea o actualiza temporadas y episodios sin tocar `vigilada`/`vigilado`, y rellena `numero_absoluto` según `orden_episodios`. Temporada 0 (especiales) nace no vigilada.

## Para el hilo de indexadores

```python
from ecoarr.catalogo import parsear_release, emparejar, consultas_texto, filtrar_releases

info = parsear_release("La Casa De Papel - Temporada 2 [HDTV 720p][Cap.205][AC3 5.1 Castellano]")
# titulo="La Casa De Papel", temporadas=[2], episodios=[5], fuente="hdtv", resolucion=720, idiomas=["es"]

emparejar(info, obra)            # Emparejamiento(puntuacion 0..1, coincide, alias, motivo)
consultas_texto(obra, max_variantes=2)   # ["La casa de papel", "Money Heist"]
filtrar_releases(infos, obra, temporada=2, episodio=5)  # incluye packs de la temporada
```

- `fuente` (minúscula, valores fijos): `cam, ts, tc, workprint, screener, brdisk, bdremux, microhd, bluray, webdl, webrip, hdrip, hdtv, tvrip, dvd, dvdrip, vhsrip`. `ts` cubre TS, HDTS y Telesync. BDRip/BRRip cuentan como `bluray` (la resolución los separa).
- `resolucion`: `int` (480, 576, 720, 1080, 2160) o `None`.
- `idiomas` (audio): ISO 639-1, latino `es-419`. «Dual» sin más añade `es`. VOSE no añade audio español: pone `vose=True` y `subtitulos=["es"]`.
- `subtitulos`: «[Subs]» sin idioma se toma como castellano (convención de los trackers españoles).
- Episodios: `S01E02`, `S01E01-E03`, `S01E01E02`, `1x02`, `Cap.102`, `Cap.1910` (T19 E10), `Cap.301_305`, `Temporada 1`, `T1`, `Temporadas 1 a 3`, `Completa`, y absoluto de anime (`Frieren - 05`).
- `emparejar`: umbral 0,85; año ±1 tolerado (estreno en España vs. original), más diferencia en películas se rechaza (`motivo="anio"`); un release con episodios no empareja con una película (`motivo="es_serie"`).
- `consultas_texto` no añade `S01E02` por defecto: una consulta solo por título trae todos los episodios y ahorra presupuesto; `sufijo="sxxexx"|"temporada"|"cap"` lo fuerza.

## Límites de TMDB

20 peticiones/s y 8 en paralelo por proceso, reintento con `Retry-After` en 429 y 5xx. Caché en memoria: fichas 24 h, búsquedas 6 h, listados 1 h. El token va en el fichero de secretos (`[tmdb] token`, token de lectura v4).

## Tests

`cd backend && python -m pytest tests/catalogo` (sin red: TMDB simulado con `httpx.MockTransport`).
Los tests de `api.py`, `repositorio.py` y `trabajos.py` necesitan el esqueleto del núcleo (Postgres real) y van aparte.
