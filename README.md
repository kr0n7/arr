# Eco ARR

Gestor de películas y series en un solo contenedor. Hace en una sola app lo que normalmente se reparte entre Seerr/Overseerr (peticiones), Sonarr y Radarr (biblioteca y descargas), Prowlarr (indexadores) y Bazarr (subtítulos): catálogo, peticiones, búsqueda en trackers con límites de uso, envío al cliente torrent, importación a la biblioteca y subtítulos.

Está pensado para bibliotecas en español: el catálogo es TMDB en es-ES, la búsqueda entiende títulos en castellano y el parser lee los nombres de release de los trackers españoles.

## Índice

- [Características](#características)
- [Ventajas frente a la pila Seerr + Sonarr + Radarr + Prowlarr + Bazarr](#ventajas)
- [Cómo funciona](#cómo-funciona)
- [Instalación](#instalación)
- [Primeros pasos](#primeros-pasos)
- [Configuración](#configuración)
- [Clientes de descarga](#clientes-de-descarga)
- [Indexadores](#indexadores)
- [Catálogo y numeración de temporadas](#catálogo-y-numeración-de-temporadas)
- [Migrar desde Sonarr, Radarr, Prowlarr y Seerr](#migrar-desde-sonarr-radarr-prowlarr-y-seerr)
- [API y tokens](#api-y-tokens)
- [Copias de seguridad y actualización](#copias-de-seguridad-y-actualización)
- [Desarrollo](#desarrollo)
- [Estructura del repositorio](#estructura-del-repositorio)

## Características

**Catálogo y peticiones**
- Catálogo único de TMDB en español (es-ES, región ES): novedades, tendencias, estrenos en cines, series en emisión.
- Búsqueda en castellano o por título original, con tildes opcionales, artículos, año («Amelie 2001») y temporada («La casa de papel temporada 2», `S02`, `2x05`). Compara contra todos los alias de la obra.
- Peticiones de películas, temporadas completas o episodios sueltos. Aprobación por un admin, o automática (`ECOARR_AUTOAPROBAR`).
- Estado real en biblioteca por obra, temporada y episodio: no disponible, vigilado, pedido, descargando, parcial y disponible.

**Indexadores**
- Adaptadores para HD-Olimpo (API UNIT3D), PuntoTorrent y UnionFansub (login web), y un tipo «manual» que describe cualquier tracker web con una plantilla de selectores CSS.
- Límite de consultas y descargas por indexador (ventana, máximo, pausa mínima), más un límite global y una pausa total. Nunca se supera: la llamada se reserva antes de salir a la red.
- Perfil de huella por indexador: `automatismo` (igual que Prowlarr), `usuario` (aspecto de navegador, ritmo conservador) o `ecoarr` (se identifica como Eco ARR, sin RSS, bajo demanda y con caché).
- Alta, baja, pausa, límites y prueba desde la GUI.

**Decisión y descargas**
- Reglas de selección: descarta CAM/TS/screeners, releases sin seeders, otra temporada o episodio, tamaños imposibles para la duración; puntúa resolución, fuente, castellano, dual, proper/repack, seeders y freeleech.
- Clientes torrent configurables desde la GUI: **Transmission** y **qBittorrent**, varios a la vez, con prioridad. Cada descarga se sigue en el cliente al que se envió.
- Respeta lo que ya estaba en el cliente: un torrent que ya existía se sigue, pero nunca se quita ni se borran sus datos.
- Regla de seed (ratio o tiempo mínimo, por indexador si hace falta) antes de quitar el torrent.

**Biblioteca**
- Importación con hardlink (sin duplicar espacio) a carpetas con el estilo de Sonarr/Radarr, reutilizando la carpeta de temporada que ya exista en disco.
- Numeración oficial de temporadas para anime y series con temporadas distintas en TMDB (por ejemplo, una serie que TMDB agrupa en 1 temporada y los trackers publican en 3).
- Aviso opcional a Plex para refrescar la sección, con traducción de rutas.
- Subtítulos en castellano (subliminal: OpenSubtitles, Subtitulamos, Gestdown, Podnapisi) cuando el vídeo no trae audio ni subtítulos en castellano.

**Gestión**
- GUI web móvil primero, tema oscuro, instalable como PWA.
- Usuarios con rol admin o usuario; login con usuario y contraseña.
- API REST completa con tokens de ámbito limitado para scripts, domótica u otros agentes.
- Importador desde las bases de Sonarr, Radarr, Prowlarr y Seerr: biblioteca, indexadores, clientes de descarga, usuarios y peticiones. Idempotente y con modo ensayo.

## Ventajas

| Problema habitual con la pila clásica | En Eco ARR |
|---|---|
| Sonarr usa TVDB y Seerr/Radarr TMDB: la traducción de ids falla o cae en otra serie | Un solo catálogo (TMDB). TVDB solo aporta la numeración oficial de temporadas |
| Búsquedas en español que devuelven 0 resultados | Búsqueda con alias en varios idiomas, año y temporada interpretados |
| Parser pensado para la scene inglesa | Parser propio: `Castellano`, `Dual`, `VOSE`, `MicroHD`, `BDRemux`, `Cap.205`, absolutos de anime |
| Cinco apps, cinco bases SQLite, estados que no cuadran | Una base PostgreSQL compartida: la petición y la biblioteca leen las mismas tablas |
| Riesgo de superar los límites de un tracker privado | Gobernador con presupuesto estricto por indexador y global |
| Cinco contenedores y mucha RAM | Un contenedor; en reposo usa unos 150 MiB |

## Cómo funciona

```
                      ┌──────────────── contenedor ecoarr (s6-overlay) ────────────────┐
 navegador ──HTTP──▶  │  app (uvicorn :8080)                    worker                 │
 scripts   ──Bearer─▶ │   ├─ /api/v1  (FastAPI)                  ├─ cola de trabajos    │
                      │   └─ /        GUI estática (SvelteKit)   └─ tareas periódicas   │
                      │            │                                   │                │
                      │            └────── PostgreSQL 17 (socket unix) ┘                │
                      │                    /data/postgres                               │
                      └────────────────────────────────────────────────────────────────┘
                                │                    │                    │
                     TMDB / TVDB (catálogo)   indexadores (vía      Transmission / qBittorrent
                                              gobernador de límites)  · Plex · subtítulos
```

Recorrido de una petición:

1. Un usuario pide una obra desde la GUI o la API. Si se aprueba, se encola `peticiones.procesar`.
2. El worker busca en cada indexador activo, siempre dentro del presupuesto del gobernador. En series con mapa de temporadas busca con la numeración oficial.
3. Cada release se parsea, se empareja con la obra y pasa las reglas de decisión. Se elige el mejor pack o episodio.
4. El `.torrent` o magnet va al cliente de descargas preferido, con la etiqueta `ecoarr` y la categoría del tipo de obra.
5. `descargas.seguimiento` (cada 60 s) mira el progreso. Al terminar, hace hardlink a la biblioteca, avisa a Plex si está configurado y busca subtítulos si faltan.
6. Cuando se cumple el seed, quita el torrent y borra los datos de descargas solo si todos los vídeos están enlazados en la biblioteca.

Detalles técnicos:
- La cola de trabajos vive en PostgreSQL (`FOR UPDATE SKIP LOCKED` + `NOTIFY`), sin Redis.
- Un esquema por módulo en la misma base (`acceso`, `catalogo`, `peticiones`, `indexadores`, `descargas`, `biblioteca`, `sistema`…).
- Las credenciales no están en la base: van en un fichero TOML montado en solo lectura.

Contratos (endpoints, modelo de datos, cola y gobernador): [docs/API.md](docs/API.md).

## Instalación

Requisitos:
- Docker con Compose (cualquier Linux, NAS Synology/QNAP/Unraid, etc.), amd64 o arm64.
- Unos 768 MB de RAM reservables para el contenedor.
- Un cliente torrent accesible por red (Transmission 3+ o qBittorrent 4.1+).
- Un token de lectura de la API de TMDB (gratuito, themoviedb.org → Ajustes → API).
- La carpeta de descargas y la biblioteca en el mismo sistema de ficheros, para que los hardlinks funcionen.

### 1. Fichero de secretos

Copia [`ecoarr.example.toml`](ecoarr.example.toml) fuera del repo, rellena al menos `[tmdb] token` y protege el fichero:

```bash
mkdir -p /srv/ecoarr/data
cp ecoarr.example.toml /srv/ecoarr/secretos.toml
chmod 600 /srv/ecoarr/secretos.toml
```

### 2. Compose

Parte de [`compose.example.yaml`](compose.example.yaml):

```yaml
services:
  ecoarr:
    image: ghcr.io/kr0n7/ecoarr:latest
    container_name: ecoarr
    restart: unless-stopped
    ports:
      - "8080:8080"
    environment:
      TZ: Europe/Madrid
      PUID: "1000"   # usuario con acceso de escritura a descargas y biblioteca
      PGID: "1000"
    volumes:
      - /srv/ecoarr/data:/data
      - /srv/ecoarr/secretos.toml:/run/secrets/ecoarr.toml:ro
      - /srv/media:/srv/media   # descargas y biblioteca
    mem_limit: 768m
```

Monta la carpeta de medios **con la misma ruta que ve el cliente torrent**. Si no es posible, configura el ajuste `descargas.mapeo_rutas` (abajo).

```bash
docker compose up -d
docker compose logs -f ecoarr
```

Para construir la imagen tú mismo: `docker build -t ecoarr .` (con `--build-arg REGISTRO=mirror.gcr.io/library` si Docker Hub limita las descargas).

### 3. Primer acceso

Abre `http://<servidor>:8080`. Si no hay usuarios, la GUI ofrece crear el primer admin. Alternativa: `ECOARR_ADMIN_USUARIO` y `ECOARR_ADMIN_PASSWORD` en el primer arranque.

Al arrancar, el contenedor inicializa PostgreSQL en `/data/postgres` si no existe y aplica las migraciones. Salud: `GET /api/v1/sistema/salud`.

## Primeros pasos

1. **Cliente de descargas**: Cuenta → Clientes de descarga → Añadir. Elige Transmission o qBittorrent, URL y usuario, y pon la contraseña en el fichero de secretos (`[transmission] password = "…"`). Pulsa «Probar conexión».
2. **Indexadores**: Cuenta → Indexadores → Añadir. Cada tipo propone URL, sección de secretos, perfil de huella y límites. Pon las credenciales en el fichero de secretos y pulsa «Probar».
3. **Rutas**: ajusta con la API (`PUT /api/v1/sistema/ajustes/{clave}`) la carpeta de descargas, las categorías y las raíces de la biblioteca si no coinciden con los valores por defecto (ver [Ajustes](#ajustes-en-la-base)).
4. **Pide algo** desde Buscar. La ficha muestra el estado de la petición y de la descarga en vivo.

Si vienes de Sonarr/Radarr, el [importador](#migrar-desde-sonarr-radarr-prowlarr-y-seerr) hace los pasos 1 y 2 por ti.

## Configuración

Cada cosa en un sitio:

| Dónde | Qué | Ejemplo |
|---|---|---|
| Variables de entorno `ECOARR_*` | Arranque del proceso | base de datos, cookie segura, autoaprobar |
| Fichero de secretos (TOML, solo lectura) | Credenciales | tokens de TMDB/TVDB, trackers, contraseñas de los clientes, Plex |
| Base de datos (GUI o API) | Indexadores, clientes de descarga, usuarios y ajustes | rutas, regla de seed, límites |

### Variables de entorno

| Variable | Defecto | Uso |
|---|---|---|
| `ECOARR_BD_URL` | en el contenedor: socket unix interno | URL de PostgreSQL (asyncpg) |
| `ECOARR_PG_INTERNO` | `1` | `0` para usar un PostgreSQL externo (con `ECOARR_BD_URL`) |
| `ECOARR_PUERTO` | `8080` | Puerto interno |
| `ECOARR_SECRETOS` | `/run/secrets/ecoarr.toml` | Ruta del fichero de secretos |
| `ECOARR_DATOS` | `/data` | Datos persistentes: PostgreSQL y sesiones de los trackers |
| `ECOARR_WEB_DIR` | `/app/web` | Estáticos de la GUI |
| `ECOARR_COOKIE_SECURE` | `0` | `1` si se sirve por HTTPS |
| `ECOARR_AUTOAPROBAR` | `0` | `1`: las peticiones de usuarios normales nacen aprobadas |
| `ECOARR_ADMIN_USUARIO` / `ECOARR_ADMIN_PASSWORD` | — | Crea el primer admin si no hay usuarios |
| `ECOARR_SESION_DIAS` | `30` | Caducidad de la sesión sin uso |
| `ECOARR_LOGIN_MAX_FALLOS` / `ECOARR_LOGIN_VENTANA_MIN` | `5` / `15` | Intentos de login por usuario e IP (y 4 veces eso por usuario desde cualquier IP) |
| `ECOARR_PROXIES_CONFIANZA` | `127.0.0.1` | IPs de proxies inversos cuyo `X-Forwarded-For` se acepta |
| `ECOARR_TRANSMISSION_URL` / `ECOARR_TRANSMISSION_USUARIO` | — | Respaldo: Transmission que se usa solo si no hay ningún cliente dado de alta |
| `PUID` / `PGID` / `PGIDS_EXTRA` | `1000` / `1000` / — | Usuario, grupo y grupos extra de la app (ver [docker/README.md](docker/README.md)) |
| `TZ` | — | Zona horaria |

### Fichero de secretos

Plantilla en [`ecoarr.example.toml`](ecoarr.example.toml). Indexadores y clientes apuntan a una sección con `secreto_ref`.

| Sección | Claves | Para |
|---|---|---|
| `[tmdb]` | `token` | Catálogo. Obligatorio |
| `[tvdb]` | `apikey`, `pin` (clave de suscriptor) | Numeración oficial de temporadas. Opcional |
| `[hdolimpo]` | `token` | Indexador HD-Olimpo |
| `[puntotorrent]`, `[unionfansub]` | `usuario`, `password` (o `cookie`) | Indexadores web |
| `[transmission]`, `[qbittorrent]` | `password` | Clientes de descarga (el nombre de la sección es libre) |
| `[plex]` | `token` | Aviso de refresco a Plex, si se activa |
| `[opensubtitles]` | `usuario`, `password` | Proveedor de subtítulos |

Los ficheros `secretos*.toml` están en `.gitignore`. Nunca subas credenciales al repositorio.

### Ajustes en la base

`GET /api/v1/sistema/ajustes` y `PUT /api/v1/sistema/ajustes/{clave}` (admin). Los defectos (en `backend/ecoarr/ajustes_app.py`) siguen la estructura típica de un NAS Synology con Plex; cámbialos si tu árbol es otro.

| Clave | Defecto | Qué es |
|---|---|---|
| `descargas.carpeta` | `/volume1/plex/downloads` | Carpeta de descargas. Solo se borran datos dentro de ella |
| `descargas.categorias` | películas → `radarr`, `…/downloads/radarr`; series → `sonarr`, `…/downloads/sonarr` | Subcarpeta y etiqueta por tipo |
| `descargas.mapeo_rutas` | `{"remota": "/volume1/plex", "local": "/volume1/plex"}` | Ruta que ve el cliente torrent → ruta que ve el contenedor |
| `descargas.quitar_tras_seed` | `true` | Quitar el torrent al cumplir el seed |
| `seed.regla` | ratio 1,0 o 4 días, basta una | Regla de seed general |
| `importacion.raices` | `/volume1/plex/Peliculas`, `/volume1/plex/Series` | Raíces de la biblioteca |
| `importacion.formatos` | estilo Plex con `{tmdb-N}` | Plantillas de nombre de carpeta y fichero |
| `plex` | `null` | Sin aviso (Plex detecta los cambios por su cuenta). Para activarlo: `{"url": "http://plex:32400", "secciones": {"pelicula": 1, "serie": 2}, "rutas": {"local": "<ruta en Eco ARR>", "remota": "<ruta en Plex>"}}` y `[plex] token` |
| `indexadores.prowlarr_user_agent` | `Prowlarr/3.1.0.5799 (alpine 3.24.4)` | User-Agent del perfil `automatismo` |
| `indexadores.pausa_global` | `false` | Corta todo acceso a indexadores |
| `indexadores.presupuesto_global` | sin límite | Presupuesto común a todos |
| `subtitulos.proveedores` | opensubtitlescom, subtitulamos, gestdown, podnapisi | Proveedores de subtítulos |

## Clientes de descarga

Se gestionan como los indexadores: Cuenta → Clientes de descarga, o `/api/v1/clientes-descarga`.

- **Tipos**: `transmission` (RPC, `http://host:9091/transmission/rpc`) y `qbittorrent` (Web API v2, `http://host:8080`).
- **Credenciales**: el usuario se guarda en la base y la contraseña en el fichero de secretos, en la sección que indiques (`secreto_ref`). qBittorrent sin usuario usa la opción «Bypass authentication» para la red local.
- **Varios clientes**: las descargas nuevas van al cliente activo con menor `prioridad`. Cada descarga recuerda su cliente y se sigue en él aunque cambie el preferido. Si se borra un cliente, sus descargas en curso pasan al preferido.
- **Parar un cliente** (`activo = false`) deja de enviarle descargas nuevas, pero sigue el seguimiento de las que ya tiene.
- **Probar**: `POST /api/v1/clientes-descarga/{id}/probar` devuelve la versión del cliente o el error.
- **Respaldo**: sin ningún cliente en la base se usa `ECOARR_TRANSMISSION_URL` (o `[transmission] url`). Sin nada configurado, las descargas fallan con un aviso claro.

Las descargas de Eco ARR llevan la etiqueta `ecoarr` (labels en Transmission, tags en qBittorrent). Lo que no lleva la etiqueta no se toca.

## Indexadores

Cada indexador tiene tipo, URL, sección de secretos, perfil de huella, prioridad y uno o varios presupuestos (ventana, `max_consultas`, `max_grabs`, `intervalo_min_segundos`). La llamada se registra antes de salir a la red. Si no queda presupuesto, el trabajo se reprograma para cuando haya hueco.

| Perfil | Para | Presupuesto por defecto |
|---|---|---|
| `automatismo` | Trackers que admiten Prowlarr. Envía lo mismo que Prowlarr | 300 consultas y 10 descargas al día, 2 s |
| `ecoarr` | Trackers que piden una herramienta identificada y de bajo impacto. Sin RSS, caché de 12 h | 30 y 5 al día, 30 s más margen aleatorio |
| `usuario` | Trackers que exigen aspecto de navegador | 60 y 5 al día, 20 s más margen aleatorio |

Autenticación: token (API), usuario y contraseña (POST o formulario con campos ocultos) o cookie pegada a mano. Las cookies de sesión se guardan en `$ECOARR_DATOS/sesiones/` (0600).

Detalle, plantillas para trackers web y reglas de decisión: [docs/INDEXADORES.md](docs/INDEXADORES.md).

## Catálogo y numeración de temporadas

- TMDB es-ES es el catálogo. La obra se identifica por `tipo` + `tmdb_id`.
- Cuando TMDB agrupa las temporadas de otra forma que los trackers (habitual en anime), cada serie puede tener un mapa de temporadas oficiales. Origen por prioridad: manual (`PUT /api/v1/catalogo/obras/{id}/mapa-temporadas`) > TVDB (con `[tvdb] apikey`) > grupo «Seasons» de TMDB.
- Con mapa, la ficha muestra las temporadas oficiales, las búsquedas usan esa numeración, un release `S03E06`, `S01E54` o `- 54` casa con el mismo episodio, y el fichero se nombra en numeración oficial.

Detalle: [docs/CATALOGO.md](docs/CATALOGO.md).

## Migrar desde Sonarr, Radarr, Prowlarr y Seerr

`python -m ecoarr.importar`, dentro del contenedor, lee esas bases en solo lectura y crea obras, ficheros, vigilancia, indexadores (con sus límites), clientes de descarga, usuarios y peticiones. Las credenciales van al fichero de secretos, nunca a la base. Tiene modo `--simular` y se puede repetir sin duplicar nada. Guía: [docs/IMPORTAR.md](docs/IMPORTAR.md).

## API y tokens

- Base `/api/v1`. Documentación interactiva en `/api/docs`, OpenAPI en `/api/openapi.json`.
- **Sesión (GUI)**: `POST /api/v1/auth/login` deja la cookie `ecoarr_sesion`. Las escrituras con cookie exigen la cabecera `X-Requested-With: ecoarr`.
- **Tokens**: se crean en Cuenta o con `POST /api/v1/tokens`. El token completo (`eco_<prefijo>_<secreto>`) se muestra una vez; solo se guarda su hash.
- **Ámbitos**: `admin` ⊃ `peticiones` ⊃ `lectura`. Un token nunca tiene más ámbito que su dueño.

```bash
curl -H "Authorization: Bearer eco_xxxx_yyyy" "http://servidor:8080/api/v1/catalogo/buscar?q=la%20casa%20de%20papel"
curl -H "Authorization: Bearer eco_xxxx_yyyy" http://servidor:8080/api/v1/peticiones
```

Endpoints, errores y modelo de datos: [docs/API.md](docs/API.md).

## Copias de seguridad y actualización

- Todo el estado está en `/data` y en el fichero de secretos. Copia en caliente: `docker exec -u postgres ecoarr pg_dump -h /run/postgresql ecoarr > ecoarr.sql`.
- Actualizar: `docker compose pull && docker compose up -d`. Las migraciones se aplican solas al arrancar.

## Desarrollo

Backend (Python 3.13 y PostgreSQL):

```bash
cd backend
python3.13 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
export ECOARR_BD_URL=postgresql+asyncpg://ecoarr@localhost:5432/ecoarr_test
alembic upgrade head && alembic check
pytest -q
```

Ningún test sale a la red: TMDB, TVDB, trackers, clientes torrent y Plex van simulados con `httpx.MockTransport`. Más en [backend/README.md](backend/README.md).

GUI (`web/`, Node 22): `npm install`, `npm run dev:mock` (sin backend) o `npm run dev` (contra el backend en `:8080`), `npm run build`. Más en [web/README.md](web/README.md).

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)): en cada PR aplica migraciones, ejecuta `alembic check` y `pytest`, y construye la imagen. Al hacer push a la rama por defecto publica `ghcr.io/kr0n7/ecoarr:latest`.

Normas: una migración nueva se encadena a la última y nunca se edita una publicada; un cambio de contrato se documenta en `docs/` en el mismo PR; nada de secretos en el repo ni en los tests.

## Estructura del repositorio

```
.
├── Dockerfile                imagen única (GUI + Python + PostgreSQL 17 + s6-overlay)
├── compose.example.yaml      ejemplo de despliegue
├── ecoarr.example.toml       plantilla del fichero de secretos
├── docker/                   servicios s6 y scripts de arranque
├── backend/ecoarr/
│   ├── main.py config.py db.py secretos.py ajustes_app.py
│   ├── auth/  api/v1/  jobs/  models/  schemas/
│   ├── catalogo/             TMDB, TVDB, búsqueda, alias, parser, numeración
│   ├── indexadores/          gobernador, huella, adaptadores, plantillas, RSS, motor
│   ├── decision/             selección de releases
│   ├── descargas/            clientes torrent, seguimiento, importación, Plex, seed
│   ├── subtitulos/           búsqueda de subtítulos
│   └── importar/             migración desde Sonarr/Radarr/Prowlarr/Seerr
├── backend/migrations/       Alembic
├── backend/tests/            pytest por módulo
├── web/                      GUI SvelteKit
└── docs/                     contratos y guías
```
