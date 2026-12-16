# Indexadores, decisión, descargas y subtítulos

Código: `backend/ecoarr/{indexadores,decision,descargas,subtitulos}`. Tests: `cd backend && python -m pytest tests/indexadores tests/decision tests/descargas tests/subtitulos` (Postgres de pruebas, como el resto). **Ninguna prueba toca un tracker real**: todo va con `httpx.MockTransport`.

## Flujo

`peticiones.procesar` → buscar en cada indexador activo (siempre dentro de `reservar()` del gobernador) → parsear y emparejar con `ecoarr.catalogo` → reglas de decisión → `.torrent`/magnet al cliente de descargas preferido con etiqueta `ecoarr` → `descargas.seguimiento` (cada 60 s) → hardlink a la biblioteca + aviso a Plex → `subtitulos.buscar` si no hay audio ni subs en castellano → quitar del cliente solo cuando se cumple el seed.

Gasto de presupuesto: HD-Olimpo 1 consulta por `tmdbId` (+ temporada). Indexadores de texto: título es-ES y, si no aparece la obra, original/alias (máx. `max_variantes`, 2 por defecto). Una temporada se busca una sola vez y de esos resultados se elige el pack o cada episodio. `indexadores.rss` no hace ni una consulta si no hay peticiones pendientes.

## Huella por indexador (`indexador.perfil_huella`)

| Perfil | Para | Qué envía |
|---|---|---|
| `automatismo` | Trackers que admiten Prowlarr (HD-Olimpo, PuntoTorrent) | Lo mismo que Prowlarr: `User-Agent` del ajuste `indexadores.prowlarr_user_agent`, `Accept-Encoding: gzip, br`, HTTP/2 si lo hay, sin `Accept` ni `Referer` en búsquedas, `Referer` = web en el login, rutas y parámetros de las definiciones `hdolimpo-api.yml` y `puntotorrent.yml` en el mismo orden. Sin ese ajuste no sale ninguna petición. |
| `ecoarr` | Trackers que piden una herramienta identificada y de bajo impacto (UnionFansub) | `User-Agent: EcoARR/<versión> (+bajo demanda)`. Sin RSS, solo búsquedas de peticiones, caché de 12 h, presupuesto 30 consultas / 5 grabs al día, 30 s entre peticiones más hasta 5 s aleatorios. |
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

El botón «Probar» (`indexadores.probar`) hace login y una búsqueda vacía.

## Numeración oficial (series con mapa de temporadas)

La base de datos y las peticiones van en numeración TMDB; los trackers publican con la oficial. En series con `mapa_temporadas` (anime como One Piece o Detective Conan, o series que TMDB agrupa en una sola temporada), `indexadores/numeracion_obra.py`:

- **Consulta**: los episodios pendientes se agrupan por temporada oficial y se busca esa (p. ej. HD-Olimpo `seasonNumber=3` para los episodios TMDB S01E49-60 de una serie con 3 temporadas oficiales).
- **Decisión**: el release se pasa a TMDB antes de evaluarlo. «S03E06» (oficial), «S01E54» (TMDB) y el absoluto «- 54» casan con el mismo episodio; un pack «S03» equivale a sus episodios TMDB. «2nd Season - 06» se lee como temporada 2, no como absoluto 6.
- **Guardado**: `release.parseo` queda en TMDB, con la numeración original en `_oficial`.
- **Importación**: el fichero se casa en TMDB y se nombra en oficial (`Season 03/S03E06`, como Sonarr).
- RSS hace la misma traducción. Sin mapa solo se traducen los absolutos.

## Clientes de descarga

Código: `descargas/clientes.py` (selección), `descargas/transmission.py` y `descargas/qbittorrent.py` (misma interfaz: `version`, `anadir`, `torrents`, `quitar`). Tabla `descargas.cliente`; API `/api/v1/clientes-descarga`.

- **Envío**: `motor.grab` abre el cliente activo de menor `prioridad` y guarda su id en `descarga.cliente_id`.
- **Seguimiento**: `descargas.seguimiento` agrupa las descargas activas por cliente y consulta cada uno. Una descarga cuyo cliente se borró pasa al preferido. Si un cliente falla, los demás se siguen igual; el trabajo solo falla si fallan todos.
- **Duplicados**: si el torrent ya estaba en el cliente (Transmission devuelve `torrent-duplicate`; en qBittorrent se comprueba el hash antes de añadir), la descarga se marca `propia = false`: se sigue y se importa, pero nunca se quita ni se borran sus datos.
- **Hash en qBittorrent**: `/torrents/add` no lo devuelve, así que se calcula (infohash v1 del `.torrent` o `btih` del magnet, también en base32).
- **Respaldo**: sin clientes en la base, `ECOARR_TRANSMISSION_URL`/`_USUARIO` o `[transmission] url/usuario/password`. Sin nada, `SinCliente`.

## Secretos y ajustes

Secretos: `[hdolimpo] token`, `[puntotorrent] usuario/password`, `[unionfansub] usuario/password`, `[<secreto_ref del cliente>] password`, `[plex] token`, `[opensubtitles] usuario/password`.

Ajustes (`sistema.ajuste`, defectos en `ecoarr/ajustes_app.py`): `indexadores.prowlarr_user_agent`, `descargas.carpeta`, `descargas.categorias`, `descargas.mapeo_rutas`, `descargas.quitar_tras_seed`, `seed.regla`, `importacion.raices`, `importacion.formatos`, `plex` (por defecto `null`, sin aviso; si se activa, `{"url", "secciones": {"pelicula", "serie"}, "rutas": {"local", "remota"}}`: `local` es la ruta de la biblioteca en Eco ARR y `remota` la misma carpeta vista desde Plex; sin `rutas`, Plex recibe una carpeta que no conoce y no escanea nada), `subtitulos.proveedores`, `decision.duracion_defecto_min`.

## Decisión

Rechaza CAM, TS, TC, WORKPRINT y BR-DISK; sin seeders; emparejamiento < 0,85 (mismo umbral que el catálogo); año ±1 en películas; otra temporada o episodio; calidad fuera del perfil; más de 100 MB/min en películas o 130 en series; sin audio castellano si el perfil lo exige (idioma desconocido se admite: los trackers españoles lo omiten). Puntúa resolución, fuente, castellano (+25), dual, proper/repack, seeders, freeleech y emparejamiento.

## Limitaciones conocidas

- La duración usada para el límite de MB/min es un valor por defecto (120 min películas, 45 min episodios) porque el catálogo no guarda la duración real.
- Las películas con varios vídeos (recopilaciones) y los ficheros multiepisodio quedan en `sembrando` con un evento `importacion_manual`; no hay pantalla de importación manual.
- El perfil `usuario` no ejecuta JavaScript ni iguala la huella TLS de un navegador.
