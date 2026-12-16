# Importar el stack actual

`python -m ecoarr.importar` lleva a la base de Eco ARR lo que hoy está en Sonarr, Radarr, Prowlarr y Seerr. Código en `backend/ecoarr/importar/`, tests en `backend/tests/importar/`.

## Uso (dentro del contenedor)

Montar las BBDD del stack actual en solo lectura, p. ej. en el compose de Eco ARR:

```yaml
    volumes:
      - /volume1/docker/arr:/importar:ro
```

Ensayo (no guarda nada; consulta TMDB):

```bash
docker exec ecoarr s6-setuidgid ecoarr python -m ecoarr.importar \
  --sonarr /importar/sonarr/sonarr.db --radarr /importar/radarr/radarr.db \
  --prowlarr /importar/prowlarr/prowlarr.db --seerr /importar/seerr/db/db.sqlite3 \
  --escanear-peliculas --usuario javucio=javi --simular --informe /data/importacion/ensayo.json
```

Si el ensayo cuadra, la misma orden sin `--simular`. Se puede repetir: no duplica nada.

Como `ecoarr` (no root): Postgres autentica por usuario del sistema (peer). Requisitos: la base ya migrada (el contenedor lo hace al arrancar) y `[tmdb] token` en secretos. Mejor con Sonarr/Radarr/Prowlarr/Seerr **parados**: las BBDD van en modo WAL y en un volumen de solo lectura se abren con `immutable=1`, que no ve lo que aún esté en el `-wal`.

| Opción | Defecto | Qué hace |
|---|---|---|
| `--sonarr/--radarr/--prowlarr/--seerr` | — | BBDD SQLite de cada app (al menos una) |
| `--simular` | no | Lo hace todo en una transacción y la deshace; no escribe ficheros |
| `--ruta A=B` | `/data=/volume1/plex` | Cómo ven las rutas Sonarr/Radarr → cómo las ve Eco ARR. Repetible |
| `--sin-comprobar-disco` | no | Por defecto un fichero que no se ve en disco no se importa y sale en el informe |
| `--secretos-salida` | `/data/importacion/secretos-importados.toml` | Credenciales de Prowlarr (0600). Solo añade claves que falten; si apunta al fichero de secretos real (escribible), lo completa sin tocar lo demás |
| `--credenciales` | `/data/importacion/usuarios.txt` | Contraseñas iniciales de los usuarios creados desde Seerr (0600) |
| `--usuario A=B` | — | Renombra un usuario de Seerr; si `B` ya existe en Eco ARR se reutiliza (no cambia su contraseña) |
| `--dias-grabs N` | `30` | Adopta grabs de los últimos N días sin importar (0 = ninguno) |
| `--escanear-peliculas [RAIZ]` | — (sin valor: `/volume1/plex/Peliculas`) | Recorre la raíz con subcarpetas (`Peliculas/Disney/…`) y registra las películas que Radarr no conoce. Repetible |
| `--refrescar-tmdb` | no | Vuelve a pedir a TMDB las series ya importadas (recalcula el mapa de temporadas) |
| `--informe` | — | Informe completo en JSON |

## Qué importa

- **Radarr** (`Movies` + `MovieMetadata` + `MovieFiles`): una obra por película. TMDB: si la carpeta tiene `{tmdb-N}` manda la carpeta; si no, el `TmdbId` de Radarr. Vigilancia, raíz (carpeta padre: `Peliculas` o `Anime/Peliculas`) y fichero con calidad, idiomas de audio/subs y duración del MediaInfo; tamaño, dispositivo e inodo se leen del disco.
- **Sonarr** (`Series` + `Episodes` + `EpisodeFiles`): TMDB por carpeta `{tmdb-N}` > `/find` de TMDB con el `tvdb_id` > `TmdbId` de Sonarr > `/find` con IMDb. Temporadas y episodios se rehacen desde TMDB. Sonarr numera como TVDB, así que cada fichero se casa por: mapa de temporadas oficiales de la obra (TVDB o grupo «Seasons» de TMDB) → temporada+episodio si la fecha de emisión cuadra → fecha de emisión (series de cortos como Looney Tunes o La Pantera Rosa; si hay varios el mismo día, por orden) → temporada+episodio → absoluto de Sonarr. Lo que no casa se importa sin episodio y sale en el informe. Vigilancia de serie, temporadas y episodios.
- **Películas en disco fuera de Radarr** (`--escanear-peliculas`): cualquier vídeo bajo la raíz, a cualquier profundidad, que no esté ya registrado. TMDB por `{tmdb-N}`/`[tmdbid-N]` en carpeta o nombre; si no, búsqueda en TMDB por título y año del nombre de la carpeta (o del fichero si está suelto en la raíz), aceptando año ±1 (prefiere el exacto) y título con similitud ≥ 0,9. Se prueban la carpeta y el nombre del fichero, así que vale tanto `Ghibli/Cuentos de Terramar (2006)/x.mkv` como `Ghibli/Cuentos de Terramar (2006).mkv`. Sin año solo casa si el título coincide exactamente con uno y solo uno de los 5 primeros resultados, y sale en «casadas sin año, revisar». Lo demás va al informe, no se adivina. La raíz de la obra es la carpeta padre (p. ej. `Peliculas/Disney`) y se crea sin vigilar.
- **Historial de Sonarr/Radarr**: grabs sin importar ni fallar de los últimos N días → `descargas.descarga` en `descargando` con `propia = false`: Eco ARR la sigue pero nunca la quita de Transmission ni borra sus datos. Si el torrent ya no está, el seguimiento la marca `fallida`.
- **Prowlarr**: indexadores Cardigann `hdolimpo-api` y `puntotorrent` → tipos `hdolimpo` y `puntotorrent`, perfil de huella `automatismo`, prioridad, activo, límites (`queryLimit`/`grabLimit` por día u hora; sin límite → 300/10 al día) y `seedRatio` → `ajustes.seed_ratio`. Las credenciales (`apikey`, `username`, `password`) van a `[hdolimpo] token` y `[puntotorrent] usuario/password` del fichero de secretos, nunca a la base ni a la salida. El resto de indexadores se listan como «no soportado».
- **Seerr** (`user`, `media`, `media_request`, `season_request`; sin 4K): usuarios (admin si es el id 1 o tiene el permiso ADMIN) con contraseña aleatoria, y peticiones con su estado (pendiente, aprobada, rechazada, fallida, disponible), fecha, quién aprobó y temporadas pedidas. Si la obra no está, se crea desde TMDB.

## Reprocesar lo que no casó

Repetir la misma orden: los ficheros ya registrados se vuelven a casar con las reglas actuales (sin episodio o con uno distinto: cuentan como «recasados»), y los vídeos de disco no reconocidos se vuelven a buscar. Con `--refrescar-tmdb` además se recalcula el mapa de temporadas de cada serie (útil si se añade la clave de TVDB).

```bash
docker exec ecoarr s6-setuidgid ecoarr python -m ecoarr.importar \
  --sonarr /importar/sonarr/sonarr.db --escanear-peliculas --refrescar-tmdb --dias-grabs 0 \
  --simular --informe /data/importacion/reproceso.json
```

Sin `--simular` para aplicarlo. Sin `--radarr`, `--prowlarr` ni `--seerr` no toca nada de eso.

## Idempotencia

Cada cosa se busca por su clave antes de crearla: obra (`tmdb_id`+tipo), fichero (ruta), indexador (nombre), usuario (nombre), petición (obra+usuario), descarga (hash), secreto (sección+clave). La vigilancia de Sonarr/Radarr solo se aplica a las obras que crea esa ejecución, para no pisar cambios hechos después en Eco ARR. Una segunda pasada solo vuelve a llamar a `/find` de TMDB.

## Informe

Se imprime siempre (y en JSON con `--informe`): recuentos, **obras no casadas** (sin TMDB o con TMDB caído), **ficheros sin episodio TMDB** (revisar `mapa_temporadas` u `orden_episodios` de esa serie), ficheros que no están en disco, indexadores, claves de secretos escritas (sin valores), usuarios, peticiones, descargas adoptadas y avisos (carpeta y TVDB que no coinciden, raíces inesperadas, orden de Prowlarr distinto al defecto, varias series de Sonarr que caen en la misma obra).

## Torrents ajenos

`descargas.descarga.propia = false` marca un torrent que ya existía: adoptado por el importador o devuelto por Transmission como `torrent-duplicate` al enviarlo (p. ej. una película que Javi ya sembraba desde `Peliculas/Disney`). Nunca se quita de Transmission. Si está fuera de `descargas.carpeta`, sus vídeos se registran donde están, sin hardlinks. Y, para cualquier descarga, solo se borran datos si están dentro de `descargas.carpeta`.

## Fuera del importador

- Bazarr: no hace falta su BBDD; los subtítulos se detectan en disco al buscar.
- Perfiles de calidad de Sonarr/Radarr: se usan las reglas de `decision` (docs/PLAN.md §6).
- Transmission: valores por defecto en la config (`ECOARR_TRANSMISSION_URL` = `http://192.168.1.100:9091/transmission/rpc`, `ECOARR_TRANSMISSION_USUARIO` = `javucio`); la contraseña va en `[transmission] password`. Categorías como hoy: ajuste `descargas.categorias` (películas → etiqueta `radarr`, carpeta `/volume1/plex/downloads/radarr`; series → `sonarr`, `/volume1/plex/downloads/sonarr`).
