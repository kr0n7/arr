# Configuración

Tres sitios, cada uno para una cosa:

| Dónde | Qué | Cómo se cambia |
|---|---|---|
| Variables de entorno `SPARROW_*` | Arranque del proceso | `compose.yaml` y reiniciar |
| Fichero de secretos (TOML) | Credenciales | Editar el fichero; se relee al arrancar y al probar un cliente |
| Base de datos | Todo lo demás: clientes de descarga, indexadores, carpetas, reglas | GUI (Cuenta) o API |

## Variables de entorno

| Variable | Defecto | Uso |
|---|---|---|
| `TZ` | — | Zona horaria, p. ej. `Europe/Madrid` |
| `PUID` / `PGID` | `1000` / `1000` | Usuario y grupo de la app dentro del contenedor |
| `PGIDS_EXTRA` | — | Grupos adicionales (gids separados por comas) |
| `SPARROW_PUERTO` | `8080` | Puerto interno |
| `SPARROW_SECRETOS` | `/run/secrets/sparrow.toml` | Ruta del fichero de secretos |
| `SPARROW_DATOS` | `/data` | Datos persistentes: PostgreSQL y sesiones de indexadores web |
| `SPARROW_PG_INTERNO` | `1` | `0` para usar un PostgreSQL externo |
| `SPARROW_BD_URL` | Postgres interno por socket | URL de PostgreSQL (`postgresql+asyncpg://…`) |
| `SPARROW_WEB_DIR` | `/app/web` | Estáticos de la GUI |
| `SPARROW_COOKIE_SECURE` | `0` | `1` si se sirve por HTTPS |
| `SPARROW_PROXIES_CONFIANZA` | `127.0.0.1` | IPs de proxies inversos cuyo `X-Forwarded-For` se acepta |
| `SPARROW_AUTOAPROBAR` | `0` | `1`: las peticiones de usuarios normales nacen aprobadas |
| `SPARROW_ADMIN_USUARIO` / `SPARROW_ADMIN_PASSWORD` | — | Crean el primer admin si no hay usuarios |
| `SPARROW_SESION_DIAS` | `30` | Caducidad de la sesión sin uso |
| `SPARROW_LOGIN_MAX_FALLOS` / `SPARROW_LOGIN_VENTANA_MIN` | `5` / `15` | Intentos de login por usuario e IP en la ventana (y 4× por usuario desde cualquier IP) |

## Fichero de secretos

TOML montado de solo lectura, `chmod 600`. Plantilla: [`sparrow.example.toml`](../sparrow.example.toml).

| Sección | Claves | Para |
|---|---|---|
| `[tmdb]` | `token` | Catálogo. **Obligatorio** |
| `[tvdb]` | `apikey`, `pin` (si la clave es de suscriptor) | Numeración oficial de temporadas. Opcional |
| una por cliente de descargas | `usuario`, `password` | Transmission o qBittorrent. El usuario también puede ir en la ficha del cliente |
| una por indexador | `token` (API) o `usuario` + `password` (web) o `cookie` | Indexadores |
| `[plex]` | `token` | Aviso de refresco a Plex, si se activa |
| `[opensubtitles]` | `usuario`, `password` | Proveedor de subtítulos |

El nombre de la sección de un cliente o indexador es libre: se indica en su ficha como «Sección de secretos». La GUI avisa si la sección no existe.

## Clientes de descarga

**Cuenta › Clientes de descarga** (API: `/api/v1/clientes`). Se pueden tener varios; recibe las descargas el **activo con prioridad más baja**. El seguimiento de cada descarga se hace en el cliente al que se envió.

| Campo | Qué es |
|---|---|
| Tipo | `transmission` (RPC, p. ej. `http://host:9091/transmission/rpc`) o `qbittorrent` (Web API v2, p. ej. `http://host:8080`) |
| URL | Dirección del cliente vista desde el contenedor |
| Sección de secretos | Sección con `usuario` y `password` |
| Usuario | Opcional, si prefieres no ponerlo en secretos (la contraseña siempre va en secretos) |
| Carpeta por defecto | Carpeta de descarga, **como la ve el cliente**. Vacío = la del cliente |
| Películas / Series: carpeta | Carpeta de descarga por tipo de obra |
| Películas / Series: etiqueta | Etiqueta extra (label en Transmission, tag en qBittorrent) |
| Mapeo de rutas | Prefijo como lo ve el cliente → mismo sitio visto desde Sparrow. Necesario si el cliente corre en otro contenedor o máquina con otras rutas |
| Prioridad | Menor = preferido |

Todas las descargas de Sparrow llevan además la etiqueta `sparrow`. Sparrow **solo quita torrents que llevan esa etiqueta** y que añadió él; un torrent que ya existía en el cliente se sigue pero nunca se quita ni se borran sus datos. Al quitar un torrent tras el seed, los datos solo se borran si están dentro de una carpeta de descarga del cliente y todos sus vídeos tienen enlace duro en la biblioteca.

**Probar** conecta con el cliente y muestra su versión o el error (credenciales, red).

Ejemplo de mapeo: el cliente guarda en `/downloads/peliculas/X` y Sparrow monta la misma carpeta en `/media/downloads`: remota `/downloads`, local `/media/downloads`.

## Carpetas de la biblioteca

**Cuenta › Carpetas de la biblioteca** (ajuste `importacion.raices`). Rutas **como las ve el contenedor**:

| Clave | Obligatoria | Uso |
|---|---|---|
| `pelicula` | sí | Películas |
| `serie` | sí | Series |
| `anime_pelicula` | no | Películas de animación japonesa (si está vacía, van a `pelicula`) |
| `anime_serie` | no | Series de animación japonesa (si está vacía, van a `serie`) |

«Anime» = animación con idioma original japonés según TMDB. Una obra que ya tiene carpeta en la biblioteca (p. ej. importada) sigue en la suya; la carpeta de cada obra se puede cambiar por API (`PATCH /obras/{id}` `raiz`).

Deben estar en el mismo sistema de ficheros que las carpetas de descarga.

## Ajustes

`GET /api/v1/sistema/ajustes`, `GET` y `PUT /api/v1/sistema/ajustes/{clave}` `{"valor": …}` (admin). Sin valor guardado se usa el de por defecto.

| Clave | Defecto | Uso |
|---|---|---|
| `importacion.raices` | `{"pelicula": "/media/peliculas", "serie": "/media/series"}` | Carpetas de la biblioteca (GUI: Carpetas) |
| `importacion.formatos` | estilo Plex con `{tmdb-N}` | Plantillas de nombre por tipo, p. ej. `{"pelicula": "{titulo} ({anio}) {{tmdb-{tmdb_id}}}/{titulo} ({anio}){calidad}{ext}", "serie": "{titulo} ({anio}) {{tmdb-{tmdb_id}}}/Season {temporada:02d}/{titulo} - S{temporada:02d}E{episodio:02d}{calidad}{ext}"}`. El importador copia las de Sonarr/Radarr |
| `descargas.quitar_tras_seed` | `true` | Quitar del cliente lo propio al cumplir el seed |
| `seed.regla` | `{"ratio_minimo": 1.0, "segundos_minimos": 345600, "basta_una": true}` | Cuándo se cumple el seed (ratio o 4 días). Cada indexador puede fijar su `seed_ratio` y el tracker su tiempo mínimo |
| `indexadores.prowlarr_user_agent` | `Prowlarr/3.1.0.5799 (alpine 3.24.4)` | User-Agent del perfil de huella `automatismo` |
| `indexadores.pausa_global` | `false` | `true` corta todo acceso a indexadores |
| `indexadores.presupuesto_global` | sin límite | `{"ventana_segundos", "max_consultas", "max_grabs", "intervalo_min_segundos"}` sumando todos los indexadores |
| `decision.duracion_defecto_min` | `{"pelicula": 120, "episodio": 45}` | Duración supuesta para el límite de MB por minuto |
| `subtitulos.proveedores` | `["opensubtitlescom", "subtitulamos", "gestdown", "podnapisi"]` | Proveedores de subtítulos, en orden |
| `plex` | `null` | Sin aviso (Plex detecta los cambios solo). Para avisar: `{"url": "http://plex:32400", "secciones": {"pelicula": 1, "serie": 2}, "rutas": {"local": "/media", "remota": "/data"}}` más `[plex] token`. `rutas` traduce la ruta de Sparrow a la que ve Plex |

## Indexadores

**Cuenta › Indexadores** (API: `/api/v1/indexadores`): tipo, URL, sección de secretos, perfil de huella, prioridad y límites. Detalle en [INDEXADORES.md](INDEXADORES.md).

## Perfiles de calidad

Cada obra puede tener un perfil (`decision.perfil`): calidades admitidas, MB por minuto máximos, idioma de audio obligatorio y preferencia por castellano. Sin perfil se aceptan todas las calidades válidas con 100 MB/min en películas y 130 en series. Reglas completas en [INDEXADORES.md](INDEXADORES.md#decisión).
