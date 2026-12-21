# Catálogo TMDB, búsqueda en español y parser de releases

Módulo `backend/sparrow/catalogo/`. Un solo catálogo: TMDB en es-ES, para películas y series.
IMDb y TVDB solo se guardan como ids externos (`obra.ids_externos`), nunca como clave.

## Qué resuelve respecto a un stack de varias apps

| Problema habitual | Cómo se resuelve aquí |
|---|---|
| Sonarr usa TVDB y Seerr/Radarr TMDB: la traducción de ids falla o cae en otra serie | Todo es TMDB. TVDB solo se usa en la migración (`resolver_externo` con `/find`); si TMDB no tiene el enlace, va al informe, no se adivina |
| Seerr en inglés y sin región | `language=es-ES` y `region=ES` en todas las llamadas; listados de cines/estrenos de España |
| «Amelie 2001» o «La casa de papel temporada 2» devuelven 0 resultados en TMDB | `analizar_consulta` saca el año (va como filtro) y quita «temporada N», «S02», «2x05». Si el año no da nada, se repite sin año |
| Sin tildes o con artículo no encuentra | Variantes: tal cual, sin tildes, sin artículo inicial |
| Solo se compara con un título | Alias por obra: es-ES, original, alternativos (ES, MX, AR, US, GB) y traducciones (es, en, ca, eu, gl). Lo que ya está en la biblioteca aparece aunque se busque por cualquier alias |
| Sinopsis vacía en español | Respaldo: otra traducción española y, si no hay, la inglesa |
| Parser de la scene inglesa | Parser propio para nombres españoles (abajo) |
| Temporadas oficiales distintas de TMDB (anime) | Mapa de temporadas por obra (abajo): TVDB solo para numeración, TMDB sigue de catálogo |

## Temporadas oficiales

Modelo híbrido: TMDB es el catálogo y TVDB solo aporta la numeración.

Ejemplo típico de anime: una serie que TMDB tiene como **una** temporada de 60 episodios y que oficialmente (y en los trackers) son 3 temporadas. TMDB suele tener grupos de episodios alternativos («Seasons», «Cours», arcos) que sí siguen la numeración oficial.

- Cada episodio TMDB lleva `numero_absoluto` (orden de emisión sin especiales).
- Cada serie puede tener `catalogo.obra.mapa_temporadas`: tramos «temporada oficial → rango de absolutos», p. ej. `1: 1-24`, `2: 25-48`, `3: 49-60`.
- Origen del mapa, por prioridad: **manual** (editable en `PUT /catalogo/obras/{id}/mapa-temporadas`, nunca se sobrescribe) → **TVDB** (`/series/{tvdb_id}/episodes/official`, por el `tvdb_id` de los external_ids de TMDB; necesita `[tvdb] apikey` y `pin` si la clave es de suscriptor) → **grupo «Seasons» de TMDB** (los «Cours», arcos, DVD y absoluto no se eligen solos). Si el mapa coincide con las temporadas de TMDB no se guarda.
- Si TVDB y TMDB no tienen el mismo número de episodios, el mapa lleva `revisar` con el motivo.
- `numeracion.episodios_tmdb_de_release(info, indice, mapa)`: «Temporada 2 Cap.205» → TMDB S01E29. `numero_en_tracker(...)`: el inverso, para consultas con sufijo.
- IMDb: solo `ids.imdb` desde TMDB, para indexadores que buscan por id. Sin scraping.

## API (`/api/v1/catalogo`, ámbito `lectura`)

| Ruta | Respuesta |
|---|---|
| `GET /catalogo/novedades` | `[{"id", "titulo", "items": [ResultadoBusqueda]}]` (tendencias, cines, series en emisión, próximamente, populares) |
| `GET /catalogo/recomendaciones` | `{"generado_en", "perfil", "secciones": [Seccion]}`: estanterías personalizadas desde la biblioteca (sección «Recomendaciones»). Sin cálculo aún: secciones vacías |
| `POST /catalogo/recomendaciones/refrescar` `[A]` | Encola `catalogo.recomendaciones` sin esperar al ciclo semanal |
| `GET /catalogo/buscar?q=&tipo=&anio=&limite=20` | `{"items": [ResultadoBusqueda], "total", "limite", "desplazamiento"}` |
| `GET /catalogo/tendencias?tipo=&ventana=day\|week&pagina=1` | `Pagina` |
| `GET /catalogo/listados` | claves: `cines`, `proximamente`, `peliculas_populares`, `series_en_emision`, `series_hoy`, `series_populares` |
| `GET /catalogo/listados/{clave}?pagina=1` | `Pagina` |
| `GET /catalogo/{pelicula\|serie}/{tmdb_id}` | `Ficha` = ResultadoBusqueda + `resumen, generos, duracion_min, fecha_estreno, en_emision, estado_tmdb, idioma_original, temporadas[{numero, nombre, episodios, fecha_emision, estado, tmdb_temporadas, lista}], peticion_id, ids, alias, grupos_episodios`. Si la serie tiene mapa, `temporadas` son las oficiales. `lista` trae los episodios cuando ya se conocen (obra en biblioteca o con mapa); vacía = pedirlos a `/episodios` |
| `GET /catalogo/serie/{tmdb_id}/episodios?temporada=N` | Episodios de la temporada tal como sale en la ficha: `[{temporada, numero, tmdb_temporada, tmdb_numero, absoluto, titulo, fecha_emision, estado}]`. Al pedir se manda `tmdb_temporada/tmdb_numero` |
| `GET /catalogo/obras/{obra_id}/mapa-temporadas` | `{"mapa", "texto"}` |
| `PUT /catalogo/obras/{obra_id}/mapa-temporadas` `[A]` | `{"texto": "1: 1-24\n2: 25-48\n3: 49-"}`; vacío lo borra |
| `GET /catalogo/serie/{tmdb_id}/temporada/{n}` | `Temporada` TMDB con episodios |

Estados (`estado`): `no_disponible`, `vigilado` (se sigue, nadie lo ha pedido), `pedido` (petición activa), `descargando`, `parcial`, `disponible`.
| `GET /catalogo/parsear?nombre=` | `ReleaseInfo` (depuración) |

`ResultadoBusqueda`: `tmdb_id, tipo, titulo, titulo_original, anio, sinopsis, poster, fondo, popularidad, nota, anime, en_biblioteca, obra_id, estado, puntuacion, coincide_con, motivo` (`motivo` solo en recomendaciones: por qué se sugiere). En recomendaciones puede llevar además el cruce por título: `otra_edicion_anio` (ya tienes otra edición, la de ese año), `completar_tmdb_id` y `faltan_temporadas` (la serie a medias casada por título: qué temporadas completar de tu obra).
`estado`: `no_disponible | pedido | descargando | parcial | disponible` (parcial y disponible cuentan episodios emitidos y vigilados con fichero). `anime` = animación + japonés.
`Pagina`: `items, pagina, total_paginas, total` (TMDB pagina de 20 en 20).
Imágenes: URL completa de `image.tmdb.org` (`w500` pósters, `w1280` fondos, `w300` episodios).

## Trabajo de cola

`catalogo.actualizar_obra` `{"obra_id"}`: refresca ficha y alias (los manuales se conservan), crea o actualiza temporadas y episodios sin tocar `vigilada`/`vigilado`, rellena `numero_absoluto` (según `orden_episodios`: `emision`, `absoluto` o `grupo:<id>`) y recalcula el mapa de temporadas si no es manual. Temporada 0 (especiales) nace no vigilada.

## Recomendaciones (portada «Para ti»)

El trabajo periódico semanal `catalogo.recomendaciones` destila la biblioteca en un perfil de gustos y monta estanterías, guardados como instantánea en `sistema.ajuste` (`recomendaciones.v1`); la portada los lee con `GET /catalogo/recomendaciones`, que refresca el estado al leer y retira lo que ya está completo en la biblioteca. La serie a medias se queda como `parcial` completable.

- **Perfil**: géneros TMDB por tipo ponderados por presencia (en series pesa lo que hay en disco: log de episodios; lo visto en Plex en 120 días multiplica ×2,5), décadas, idiomas, peso del anime y nota media. Las obras semilla son las series/películas con más peso.
- **Estanterías** (series primero): `rec_porque` («Porque tienes X», la semilla de serie más fuerte), `rec_series` (afines a las demás semillas de serie), `rec_anime` (afines a su anime + discover de anime bien valorado + recomendaciones de AniList resueltas a TMDB por título exacto), `rec_super` (discover por sus géneros con ≥1200 votos y nota ≥7: superproducciones) y `rec_peliculas`.
- **Puntuación**: 60 % afinidad de géneros con el perfil + 30 % nota + 10 % popularidad, con puertas (nota ≥6 y ≥25 votos; superproducciones ≥7 y ≥1200) y suma por aparecer en varias semillas. Todo lo que ya es obra (biblioteca o petición) queda excluido, y una obra solo sale en la primera estantería que la reclama.
- **Cruce por título**: TMDB da un id distinto a cada remake o reinicio, así que la exclusión por id no basta. En la generación y en la lectura se cruza además por título normalizado (título, título original y alias) dentro del mismo tipo: si es la misma edición ya resuelta, se excluye; si es otra edición, la tarjeta se queda con `otra_edicion_anio` («Tienes la de …»); si su obra está a medias, la tarjeta se queda como `parcial` con lo que falta y botón «Completar», que pide solo las temporadas que faltan de su obra.
- **Fuentes**: solo las ya integradas (TMDB, AniList, historial de Plex si está configurado). Sin claves nuevas ni servicios de pago.
- Cada tarjeta lleva `motivo` y botón de pedir en un clic (flujo de peticiones; en series pide la serie completa). La tarjeta `parcial` lleva en su lugar «Completar», con las temporadas que faltan.

## Uso desde el código

```python
from sparrow.catalogo import parsear_release, emparejar, consultas_texto, filtrar_releases

info = parsear_release("La Casa De Papel - Temporada 2 [HDTV 720p][Cap.205][AC3 5.1 Castellano]")
# titulo="La Casa De Papel", temporadas=[2], episodios=[5], fuente="hdtv", resolucion=720, idiomas=["es"]

emparejar(info, obra)            # Emparejamiento(puntuacion 0..1, coincide, alias, motivo)
consultas_texto(obra, max_variantes=2)   # ["La casa de papel", "Money Heist"]
filtrar_releases(infos, obra, temporada=2, episodio=5)  # incluye packs de la temporada
```

- `fuente` (minúscula, valores fijos): `cam, ts, tc, workprint, screener, brdisk, bdremux, microhd, bluray, webdl, webrip, hdrip, hdtv, tvrip, dvd, dvdrip, vhsrip`. `ts` cubre TS, HDTS y Telesync. BDRip/BRRip cuentan como `bluray` (la resolución los separa).
- `resolucion`: `int` (480, 576, 720, 1080, 2160) o `None`.
- `idiomas` (audio): ISO 639-1, latino `es-419`. «Dual» sin más añade `es`. VOSE no añade audio español: pone `vose=True` y `subtitulos=["es"]`.
- `subtitulos`: «[Subs]» sin idioma se toma como castellano (convención de los trackers en español).
- Episodios: `S01E02`, `S01E01-E03`, `S01E01E02`, `1x02`, `Cap.102`, `Cap.1910` (T19 E10), `Cap.301_305`, `Temporada 1`, `T1`, `Temporadas 1 a 3`, `Completa`, y absoluto de anime (`Frieren - 05`).
- `emparejar`: umbral 0,85; año ±1 tolerado (estreno en España vs. original), más diferencia en películas se rechaza (`motivo="anio"`); un release con episodios no empareja con una película (`motivo="es_serie"`).
- `consultas_texto` no añade `S01E02` por defecto: una consulta solo por título trae todos los episodios y ahorra presupuesto; `sufijo="sxxexx"|"temporada"|"cap"` lo fuerza.

## Límites de TMDB

20 peticiones/s y 8 en paralelo por proceso, reintento con `Retry-After` en 429 y 5xx. Caché en memoria: fichas 24 h, búsquedas 6 h, listados 1 h. El token va en el fichero de secretos (`[tmdb] token`, token de lectura v4).

## Tests

`cd backend && pytest tests/catalogo` (Postgres local como el resto del backend; TMDB y TVDB simulados con `httpx.MockTransport`, sin red).
`sparrow.texto.normalizar` delega en la normalización del catálogo para que `GET /obras?q=` y `alias.titulo_normalizado` usen la misma clave.
