# Indexadores, decisión, descargas y subtítulos

Código: `backend/ecoarr/{indexadores,decision,descargas,subtitulos}`. Tests: `cd backend && python -m pytest tests/indexadores tests/decision tests/descargas tests/subtitulos` (Postgres de pruebas, como el resto). **Ninguna prueba toca un tracker real**: todo va con `httpx.MockTransport`.

## Flujo

`peticiones.procesar` → buscar en cada indexador activo (siempre dentro de `reservar()` del gobernador) → parsear y emparejar con `ecoarr.catalogo` → reglas de decisión → `.torrent`/magnet a Transmission con etiqueta `ecoarr` → `descargas.seguimiento` (cada 60 s) → hardlink a la biblioteca + aviso a Plex → `subtitulos.buscar` si no hay audio ni subs en castellano → quitar de Transmission solo cuando se cumple el seed.

Gasto de presupuesto: HD-Olimpo 1 consulta por `tmdbId` (+ temporada). Indexadores de texto: título es-ES y, si no aparece la obra, original/alias (máx. `max_variantes`, 2 por defecto). Una temporada se busca una sola vez y de esos resultados se elige el pack o cada episodio. `indexadores.rss` no hace ni una consulta si no hay peticiones pendientes.

## Huella por indexador (`indexador.perfil_huella`)

| Perfil | Para | Qué envía |
|---|---|---|
| `automatismo` | HD-Olimpo, PuntoTorrent | Lo mismo que Prowlarr: `User-Agent` del ajuste `indexadores.prowlarr_user_agent`, `Accept-Encoding: gzip, br`, HTTP/2 si lo hay, sin `Accept` ni `Referer` en búsquedas, `Referer` = web en el login, rutas y parámetros de las definiciones `hdolimpo-api.yml` y `puntotorrent.yml` en el mismo orden. Sin ese ajuste no sale ninguna petición. |
| `ecoarr` | UnionFansub (decisión de Javi) | `User-Agent: EcoARR/<versión> (+bajo demanda)`. Sin RSS, solo búsquedas de peticiones, caché de 12 h, presupuesto 30 consultas / 5 grabs al día, 30 s entre peticiones más hasta 5 s aleatorios. |
| `usuario` | Trackers que piden aspecto de navegador | `User-Agent` y `Accept-Language` obligatorios (los pones tú), `Accept` de navegador, `Referer` de la propia web, 60/5 al día, 20 s + hasta 25 s aleatorios. No ejecuta JS ni iguala la huella TLS de un navegador. |

## Autenticación (por indexador)

- **Token** (HD-Olimpo): `[hdolimpo] token`.
- **Usuario y contraseña**: modo `post` (PuntoTorrent, igual que Prowlarr) o `formulario` (lee el formulario y sus campos ocultos y lo envía; UnionFansub). Cookies de sesión en `$ECOARR_DATOS/sesiones/<id>.json` (0600, 30 días), no en la BBDD. Si la sesión caduca se hace un único relogin.
- **Cookie** pegada a mano (`[seccion] cookie = "a=1; b=2"`): alternativa para cualquier web. Si caduca, avisa y no reintenta.

## Indexador definido a mano (tipo `manual`)

La definición va en `indexador.ajustes.plantilla` (JSON, se valida con `fabrica.validar_plantilla` para el formulario de la web). Es un subconjunto de las definiciones Cardigann de Prowlarr: login, búsqueda (ruta, parámetros en orden, categorías), selector de filas y selector CSS de cada campo (`titulo`, `descarga`, `detalles`, `tamano`, `seeders`, `leechers`, `grabs`, `fecha`, `categoria`), casos para freeleech y ritmo (`rss`, `cache_minutos`). Plantillas listas en `indexadores/plantillas.py`: `PUNTOTORRENT` y `UNIONFANSUB`.

Alta de UnionFansub: tipo propio `unionfansub` (usa la plantilla `UNIONFANSUB`, no hace falta `ajustes.plantilla`). Desde la web: Cuenta → Indexadores → Añadir → UnionFansub, que ya propone perfil `ecoarr` y 30 consultas / 5 descargas al día. Por API:

```json
{"nombre": "UnionFansub", "tipo": "unionfansub", "url_base": "https://torrent.unionfansub.com/",
 "perfil_huella": "ecoarr", "secreto_ref": "unionfansub"}
```
```toml
[unionfansub]
usuario = "..."
password = "..."
```

Prueba real (15-12-2026, desde la NAS, una vez, con OK de Javi): 3 peticiones HTTP/2 con la huella EcoARR. Login por formulario OK (302 → 200), `div#statusbar` presente, 25 filas de 12 columnas leídas con los selectores de la plantilla; la fecha llega como edad relativa («4h57m») y el tamaño con coma decimal, ambos ya soportados. El fansub (`span`) falta solo en la categoría 10 (música). La descarga es `download.php?torrent=<id>&aviso=1`, sin passkey. El botón «Probar» (`indexadores.probar`) repite ese patrón: login + 1 búsqueda vacía.

## Numeración oficial (series con mapa de temporadas)

La base de datos y las peticiones van en numeración TMDB; los trackers publican con la oficial. En series con `mapa_temporadas` (boticaria, One Piece, Detective Conan…), `indexadores/numeracion_obra.py`:

- **Consulta**: los episodios pendientes se agrupan por temporada oficial y se busca esa (HD-Olimpo `seasonNumber=3` para TMDB S01E49-60 de la boticaria).
- **Decisión**: el release se pasa a TMDB antes de evaluarlo. «S03E06» (oficial), «S01E54» (TMDB) y el absoluto «- 54» casan con el mismo episodio; un pack «S03» equivale a sus episodios TMDB. «2nd Season - 06» se lee como temporada 2, no como absoluto 6.
- **Guardado**: `release.parseo` queda en TMDB, con la numeración original en `_oficial`.
- **Importación**: el fichero se casa en TMDB y se nombra en oficial (`Season 03/S03E06`, como Sonarr).
- RSS hace la misma traducción. Sin mapa solo se traducen los absolutos.

## Secretos y ajustes nuevos

Secretos (`ecoarr.toml`): `[hdolimpo] token`, `[puntotorrent] usuario/password`, `[unionfansub] usuario/password`, `[transmission] password` (url/usuario opcionales: defecto en `ECOARR_TRANSMISSION_URL/USUARIO`), `[plex] token`, `[opensubtitles] usuario/password`.

Ajustes (`sistema.ajuste`, defectos en `ecoarr/ajustes_app.py`): `indexadores.prowlarr_user_agent`, `descargas.carpeta`, `descargas.categorias`, `descargas.mapeo_rutas`, `descargas.quitar_tras_seed`, `seed.regla`, `importacion.raices`, `importacion.formatos`, `plex` (por defecto `null`, sin aviso: Plex detecta los cambios solo; si se activa, `{"url", "secciones": {"pelicula", "serie"}, "rutas": {"local": "/volume1/plex", "remota": "/data"}}`, porque Plex ve `/data` y Eco ARR manda `/volume1/plex`), `subtitulos.proveedores`, `decision.duracion_defecto_min`.

## Decisión

Rechaza CAM, TS, TC, WORKPRINT y BR-DISK; sin seeders; emparejamiento < 0,85 (mismo umbral que el catálogo); año ±1 en películas; otra temporada o episodio; calidad fuera del perfil; más de 100 MB/min en películas o 130 en series; sin audio castellano si el perfil lo exige (idioma desconocido se admite: los trackers españoles lo omiten). Puntúa resolución, fuente, castellano (+25), dual, proper/repack, seeders, freeleech y emparejamiento.

## Pendiente antes de la primera consulta real

1. **Captura de la fase 0**: el User-Agent sale de la API local de Prowlarr del NAS (3.1.0.5799, alpine 3.24.4) → `Prowlarr/3.1.0.5799 (alpine 3.24.4)`, ya por defecto en `indexadores.prowlarr_user_agent`; falta confirmarlo byte a byte con una captura y comparar petición a petición. Ajustes reales de Prowlarr: HD-Olimpo y PuntoTorrent con 300/10 al día, orden por fecha descendente (los valores por defecto de aquí), sin freeleech, sin proxy; HD-Olimpo con `seedRatio` 2 (ajuste `seed_ratio` del indexador). PuntoTorrent recomienda «Torrents per page: 100» en el perfil de la cuenta. Puntos a confirmar: codificación de `categories[]` en HD-Olimpo y de `category=40;48;` en PuntoTorrent (aquí van como `%5B%5D` y `%3B`), y si Prowlarr añade `S01E02` al `name` de HD-Olimpo cuando busca por id (aquí sí, como dice la definición).
2. **Duración real** de películas y episodios para el límite de MB/min: hoy usa 120 y 45 min por defecto porque `catalogo.obra` no guarda la duración.
3. **Formatos de nombre** de Sonarr/Radarr actuales para `importacion.formatos` (los de ahora son de respaldo, estilo Plex con `{tmdb-N}`).
4. Las películas con varios vídeos (recopilaciones) y los ficheros multiepisodio quedan en `sembrando` con un evento `importacion_manual`; falta la pantalla de importación manual.
5. **Anime con numeración distinta** (`obra.mapa_temporadas`, `ecoarr.catalogo.numeracion`): falta usar `episodios_tmdb_de_release` al casar releases con episodios; hoy se compara temporada/episodio tal cual, que solo vale cuando el tracker numera como TMDB.
