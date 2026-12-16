# Eco ARR

App propia que sustituye a Seerr, Sonarr, Radarr, Prowlarr y Bazarr en el NAS. Un único contenedor con una única base PostgreSQL: catálogo TMDB en español, peticiones, indexadores con límite de consultas, descargas en Transmission, importación a la biblioteca de Plex y subtítulos.

Transmission (paquete DSM) y Plex se quedan como están. Uso en red local; exponerlo fuera (proxy de DSM o VPN) queda para más adelante.

> Estado (16-12-2026): en construcción, sin desplegar en producción. El ecosistema actual del NAS sigue siendo el que manda. Ver [Estado y pendientes](#estado-y-pendientes).

## Índice

- [Por qué rehacerlo](#por-qué-rehacerlo)
- [Arquitectura](#arquitectura)
- [Componentes](#componentes)
- [Instalación en el NAS (Docker)](#instalación-en-el-nas-docker)
- [Configuración](#configuración)
- [Catálogo: TMDB y TVDB](#catálogo-tmdb-y-tvdb)
- [Indexadores, límites y perfiles de huella](#indexadores-límites-y-perfiles-de-huella)
- [Importar el stack actual](docs/IMPORTAR.md)
- [API y tokens](#api-y-tokens)
- [Desarrollo y tests](#desarrollo-y-tests)
- [Estructura del repositorio](#estructura-del-repositorio)
- [Estado y pendientes](#estado-y-pendientes)

## Por qué rehacerlo

Los fallos actuales vienen de cómo están cosidas esas apps entre sí, no de su configuración (detalle en [docs/PLAN.md](docs/PLAN.md)):

- Sonarr trabaja con TVDB y Seerr/Radarr con TMDB: la traducción de ids falla o cae en otra serie.
- Seerr está en inglés y sin región: búsquedas en español como «La casa de papel temporada 2» devuelven 0 resultados.
- Cada app tiene su propia base de datos (SQLite), así que el estado de una petición no coincide con el de la biblioteca.

Eco ARR usa **un solo catálogo (TMDB es-ES)** y **una sola base de datos** que leen todos los módulos, peticiones incluidas.

## Arquitectura

```
                      ┌──────────────── contenedor ecoarr (s6-overlay) ────────────────┐
 navegador ──HTTP──▶  │  app (uvicorn :8080)                    worker                 │
 scripts   ──Bearer─▶ │   ├─ /api/v1  (FastAPI)                  ├─ cola de trabajos    │
                      │   └─ /        GUI estática (SvelteKit)   └─ tareas periódicas   │
                      │            │                                   │                │
                      │            └────── PostgreSQL 17 (socket unix) ┘                │
                      │                    /data/postgres                               │
                      └────────────────────────────────────────────────────────────────┘
                                │                    │                  │
                     TMDB / TVDB (catálogo)   indexadores (vía      Transmission · Plex
                                              gobernador de límites)  · proveedores de subs
```

- **Un proceso web y un worker** comparten la misma base. La cola de trabajos vive en PostgreSQL (`FOR UPDATE SKIP LOCKED` + `NOTIFY`), sin Redis.
- **Un esquema por módulo** en la misma base (`acceso`, `catalogo`, `peticiones`, `indexadores`, `descargas`, `biblioteca`, `sistema`…). Peticiones y biblioteca leen las mismas tablas de obras: no hay una base aparte para las peticiones.
- **Gobernador**: todo acceso de red a un indexador pasa por `reservar()`, que aplica el presupuesto (ventana deslizante + intervalo mínimo) con un advisory lock de Postgres. Es lo que garantiza el máximo de peticiones.
- **Secretos fuera de la base**, en un TOML montado de solo lectura.

Contratos detallados (endpoints, modelo de datos, cola, gobernador): [docs/API.md](docs/API.md).

## Componentes

| Módulo | Código | Qué hace | Doc |
|---|---|---|---|
| Núcleo | `backend/ecoarr/{main,config,db,secretos}.py`, `auth/`, `api/`, `jobs/`, `models/`, `schemas/` | API, login y tokens, cola y worker, modelos y migraciones | [docs/API.md](docs/API.md) |
| Catálogo | `backend/ecoarr/catalogo/` | TMDB es-ES, búsqueda en español con alias, parser de releases españoles, mapa de temporadas oficiales (TVDB) | [docs/CATALOGO.md](docs/CATALOGO.md) |
| Indexadores | `backend/ecoarr/indexadores/` | Adaptadores HD-Olimpo (API) y web (PuntoTorrent, UnionFansub, plantillas), gobernador, perfiles de huella, RSS | [docs/INDEXADORES.md](docs/INDEXADORES.md) |
| Decisión | `backend/ecoarr/decision/` | Filtra y puntúa releases (calidad, castellano, tamaño, seeders) | [docs/INDEXADORES.md](docs/INDEXADORES.md#decisión) |
| Descargas | `backend/ecoarr/descargas/` | Transmission, seguimiento, hardlink a la biblioteca, aviso a Plex, regla de seed | [docs/INDEXADORES.md](docs/INDEXADORES.md) |
| Subtítulos | `backend/ecoarr/subtitulos/` | Busca subs en castellano (subliminal) si no hay audio ni subs | [docs/INDEXADORES.md](docs/INDEXADORES.md) |
| GUI | `web/` (PR #2) | SPA SvelteKit, móvil primero: inicio, búsqueda, ficha, peticiones, cuenta | `web/README.md` |
| Contenedor | `Dockerfile`, `docker/` | Imagen única: Postgres + API + worker bajo s6-overlay | [docker/README.md](docker/README.md) |

Trabajos de la cola: `peticiones.procesar`, `catalogo.actualizar_obra`, `indexadores.buscar_obra`, `indexadores.probar`, `subtitulos.buscar`. Periódicos: `descargas.seguimiento` (60 s), `indexadores.rss` (30 min, no consulta si no hay peticiones pendientes), `sistema.limpieza` (6 h).

## Instalación en el NAS (Docker)

Requisitos: Docker (Container Manager de DSM), unos 768 MB de RAM para el contenedor (en reposo usa ~145 MiB), acceso a la carpeta de descargas y biblioteca con **las mismas rutas que ve Transmission**, para que los hardlinks funcionen.

1. Construir la imagen (hasta que CI la publique en `ghcr.io/kr0n7/ecoarr`):

   ```bash
   git clone https://github.com/kr0n7/arr && cd arr
   docker build -t ecoarr .
   # Si Docker Hub devuelve 429:
   docker build --build-arg REGISTRO=mirror.gcr.io/library -t ecoarr .
   ```

2. Crear el fichero de secretos a partir de [`ecoarr.example.toml`](ecoarr.example.toml), fuera del repo y con permisos 600:

   ```bash
   mkdir -p /volume1/docker/ecoarr/data
   cp ecoarr.example.toml /volume1/docker/ecoarr/secretos.toml
   chmod 600 /volume1/docker/ecoarr/secretos.toml
   ```

3. Copiar [`compose.example.yaml`](compose.example.yaml), ajustar puerto, rutas y `image:` (`ecoarr` si la has construido en local) y arrancar:

   ```bash
   docker compose up -d
   docker compose logs -f ecoarr
   ```

4. Abrir `http://<ip-del-nas>:8080`. Si no hay usuarios, la GUI ofrece crear el primer admin. Alternativa: `ECOARR_ADMIN_USUARIO` y `ECOARR_ADMIN_PASSWORD` solo en el primer arranque.

Al arrancar, el contenedor inicializa el clúster en `/data/postgres` si no existe, crea rol y base y aplica `alembic upgrade head`. Salud: `GET /api/v1/sistema/salud`.

Copia de seguridad: todo el estado está en `/data` (Postgres) y en el fichero de secretos. Para una copia en caliente: `docker exec -u postgres ecoarr pg_dump -h /run/postgresql ecoarr > ecoarr.sql`.

## Configuración

Tres sitios, cada uno para una cosa:

| Dónde | Qué | Ejemplo |
|---|---|---|
| Variables de entorno `ECOARR_*` | Arranque del proceso | base de datos, cookie segura, autoaprobar |
| Fichero de secretos (TOML) | Credenciales | tokens de TMDB/TVDB, trackers, Transmission, Plex |
| Ajustes en la base (`sistema.ajuste`) | Comportamiento editable desde la API | rutas de descargas, regla de seed, presupuesto global |

### Variables de entorno

| Variable | Defecto | Uso |
|---|---|---|
| `ECOARR_BD_URL` | en el contenedor: socket unix interno | URL de PostgreSQL (asyncpg) |
| `ECOARR_PG_INTERNO` | `1` | `0` para usar un Postgres externo (con `ECOARR_BD_URL`) |
| `ECOARR_PUERTO` | `8080` | Puerto interno de uvicorn |
| `ECOARR_SECRETOS` | `/run/secrets/ecoarr.toml` | Ruta del fichero de secretos |
| `ECOARR_DATOS` | `/data` | Datos persistentes: Postgres y cookies de sesión de los trackers |
| `ECOARR_WEB_DIR` | `/app/web` | Estáticos de la GUI |
| `ECOARR_COOKIE_SECURE` | `0` | `1` si se sirve por HTTPS |
| `ECOARR_AUTOAPROBAR` | `0` | `1`: las peticiones de usuarios normales nacen aprobadas |
| `ECOARR_ADMIN_USUARIO` / `ECOARR_ADMIN_PASSWORD` | — | Crea el primer admin si no hay usuarios |
| `ECOARR_SESION_DIAS` | `30` | Caducidad de la sesión sin uso |
| `ECOARR_LOGIN_MAX_FALLOS` / `ECOARR_LOGIN_VENTANA_MIN` | `5` / `15` | Límite de intentos de login por usuario+IP (y 4× ese número por usuario desde cualquier IP) |
| `PUID` / `PGID` / `PGIDS_EXTRA` | `1000` / `1000` / — | Usuario y grupos de la app (NAS: `1026` / `100` / `177169`) |
| `ECOARR_TRANSMISSION_URL` | `http://192.168.1.100:9091/transmission/rpc` | Transmission del NAS (paquete DSM). `[transmission] url` en secretos manda |
| `ECOARR_TRANSMISSION_USUARIO` | `javucio` | Usuario de Transmission; la contraseña solo en `[transmission] password` |
| `ECOARR_PROXIES_CONFIANZA` | `127.0.0.1` | IPs de proxies inversos cuyo `X-Forwarded-For` se acepta (p. ej. la del proxy de DSM) |
| `TZ` | — | Zona horaria (`Europe/Madrid`) |

### Fichero de secretos

Plantilla completa en [`ecoarr.example.toml`](ecoarr.example.toml). Secciones que lee el código:

| Sección | Claves | Para |
|---|---|---|
| `[tmdb]` | `token` | Catálogo (token de lectura v4). Obligatorio |
| `[tvdb]` | `apikey`, `pin` (si la clave es de suscriptor) | Numeración oficial de temporadas. Opcional |
| `[hdolimpo]` | `token` | Indexador HD-Olimpo (API UNIT3D) |
| `[puntotorrent]` | `usuario`, `password` | Indexador PuntoTorrent (login web) |
| `[unionfansub]` | `usuario`, `password` | Indexador UnionFansub (login por formulario) |
| `[transmission]` | `password` (y opcionalmente `url`, `usuario`) | Cliente de descargas; url y usuario tienen valor por defecto en la config |
| `[plex]` | `token` | Aviso de refresco de la biblioteca (solo si se activa el ajuste `plex`) |
| `[opensubtitles]` | `usuario`, `password` | Proveedor de subtítulos |

Cualquier indexador puede usar `cookie = "a=1; b=2"` en su sección en lugar de usuario y contraseña. Los ficheros `secretos*.toml` están en `.gitignore`: **nunca se suben credenciales al repo**.

### Ajustes en la base

Se leen y cambian con `GET /api/v1/sistema/ajustes` y `PUT /api/v1/sistema/ajustes/{clave}` (admin). Defectos en `backend/ecoarr/ajustes_app.py`:

| Clave | Defecto |
|---|---|
| `indexadores.prowlarr_user_agent` | `Prowlarr/3.1.0.5799 (alpine 3.24.4)` |
| `indexadores.pausa_global` | `false`: corta todo acceso a indexadores |
| `indexadores.presupuesto_global` | sin límite global; `{"ventana_segundos","max_consultas","max_grabs","intervalo_min_segundos"}` |
| `descargas.carpeta` | `/volume1/plex/downloads` (si la categoría no trae carpeta) |
| `descargas.categorias` | películas: etiqueta `radarr`, `/volume1/plex/downloads/radarr`; series: `sonarr`, `/volume1/plex/downloads/sonarr` |
| `descargas.mapeo_rutas` | `{"remota": "/volume1/plex", "local": "/volume1/plex"}` |
| `descargas.quitar_tras_seed` | `true` |
| `seed.regla` | ratio 1,0 o 4 días, basta una |
| `importacion.raices` | `/volume1/plex/Peliculas`, `/volume1/plex/Series` |
| `plex` | `null`: no se avisa a Plex, que detecta los cambios por su cuenta (configuración recomendada). Para avisarle: `{"url": "http://…:32400", "secciones": {"pelicula": 1, "serie": 2}, "rutas": {"local": "/volume1/plex", "remota": "/data"}}` más `[plex] token`. **Hay que mapear las rutas**: Plex ve la biblioteca en `/data` y Eco ARR manda `/volume1/plex/…`; sin `rutas`, Plex recibe una carpeta que no conoce y no escanea nada |
| `subtitulos.proveedores` | opensubtitlescom, subtitulamos, gestdown, podnapisi |

## Catálogo: TMDB y TVDB

- **TMDB es-ES** es el catálogo, la búsqueda y las novedades (`language=es-ES`, `region=ES`). La obra se identifica por `tipo` + `tmdb_id`.
- La búsqueda entiende año, «temporada N», `S02`, `2x05`, tildes opcionales y artículos, y compara contra todos los alias (es-ES, original, alternativos y traducciones).
- **TVDB v4 solo para la numeración oficial de temporadas** (anime): «Los diarios de la boticaria» es 1 temporada en TMDB y 3 oficiales en los trackers. El mapa por obra se elige así: manual > TVDB > grupo «Seasons» de TMDB. Se edita en `PUT /api/v1/catalogo/obras/{id}/mapa-temporadas`.
- IMDb solo como id externo, sin scraping.

Detalle, parser de releases y límites de TMDB: [docs/CATALOGO.md](docs/CATALOGO.md).

## Indexadores, límites y perfiles de huella

### Límite de peticiones

Cada indexador tiene uno o varios presupuestos: ventana (segundos), `max_consultas`, `max_grabs` e `intervalo_min_segundos`. La llamada se registra antes de salir a la red (una que se cuelga también cuenta) y, si no hay presupuesto, se lanza `PresupuestoAgotado` en vez de consultar. Hay además un presupuesto global opcional y una pausa global.

```bash
# Uso actual del presupuesto
curl -H "Authorization: Bearer $TOKEN" http://nas:8080/api/v1/indexadores/1/presupuestos
# Cambiarlo (admin)
curl -X PUT -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '[{"ventana_segundos":86400,"max_consultas":300,"max_grabs":10,"intervalo_min_segundos":2}]' \
  http://nas:8080/api/v1/indexadores/1/presupuestos
```

### Perfiles de huella (`perfil_huella` del indexador)

| Perfil | Para | Presupuesto por defecto |
|---|---|---|
| `automatismo` | HD-Olimpo, PuntoTorrent. Envía lo mismo que Prowlarr (User-Agent, cabeceras y orden de parámetros de sus definiciones) | 300 consultas, 10 grabs al día, 2 s |
| `ecoarr` | UnionFansub. Se identifica como `EcoARR/<versión>`, sin RSS, solo bajo demanda, caché 12 h | 30 consultas, 5 grabs al día, 30 s + jitter |
| `usuario` | Trackers que piden aspecto de navegador (User-Agent y Accept-Language los pones tú) | 60 consultas, 5 grabs al día, 20 s + jitter |

Autenticación por indexador: token (HD-Olimpo), usuario y contraseña por `post` o `formulario`, o cookie pegada a mano. Las cookies de sesión se guardan en `$ECOARR_DATOS/sesiones/` (0600), no en la base. Los indexadores web se describen con una plantilla (subconjunto de Cardigann) en `indexador.ajustes.plantilla`; hay plantillas listas para PuntoTorrent y UnionFansub.

Detalle, alta de UnionFansub y reglas de decisión: [docs/INDEXADORES.md](docs/INDEXADORES.md).

## API y tokens

- Base `/api/v1`. Documentación interactiva en `/api/docs`, OpenAPI en `/api/openapi.json`.
- **Sesión (GUI)**: `POST /api/v1/auth/login` deja la cookie `ecoarr_sesion`. Las escrituras con cookie exigen la cabecera `X-Requested-With: ecoarr` (CSRF).
- **Token (scripts, Home Assistant, ECO)**: se crea en la pantalla Cuenta o con `POST /api/v1/tokens`; el token completo (`eco_<prefijo>_<secreto>`) se muestra una sola vez y solo se guarda su hash.
- **Ámbitos**: `admin` ⊃ `peticiones` ⊃ `lectura`. Un token nunca tiene más ámbito que su dueño.

```bash
# Crear un token de lectura (con sesión de admin, desde la GUI o así)
curl -X POST -b cookies.txt -H 'X-Requested-With: ecoarr' -H 'Content-Type: application/json' \
  -d '{"nombre":"home-assistant","ambito":"lectura"}' http://nas:8080/api/v1/tokens

# Usarlo
curl -H "Authorization: Bearer eco_xxxx_yyyy" "http://nas:8080/api/v1/catalogo/buscar?q=la%20casa%20de%20papel"
curl -H "Authorization: Bearer eco_xxxx_yyyy" http://nas:8080/api/v1/peticiones
```

Lista completa de endpoints, errores y modelo de datos: [docs/API.md](docs/API.md).

## Desarrollo y tests

Backend (Python 3.13, PostgreSQL local con rol `ecoarr` y base `ecoarr_test`):

```bash
cd backend
python3.13 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
export ECOARR_BD_URL=postgresql+asyncpg://ecoarr@localhost:5432/ecoarr_test
alembic upgrade head && alembic check     # migraciones al día con los modelos
pytest -q                                 # todo el backend
pytest tests/catalogo                     # o por módulo
uvicorn ecoarr.main:app --reload --port 8080
python -m ecoarr.worker
```

Ningún test sale a la red: TMDB, TVDB, trackers, Transmission y Plex van simulados con `httpx.MockTransport`. Más en [backend/README.md](backend/README.md).

GUI (`web/`, Node 22): `npm install`, `npm run dev:mock` (sin backend, API simulada) o `npm run dev` (contra el backend en `:8080`), `npm run build`. Más en `web/README.md`.

CI (`.github/workflows/ci.yml`): en cada PR levanta Postgres 17, aplica migraciones, ejecuta `alembic check` y `pytest`, y construye la imagen. Publica en `ghcr.io/kr0n7/ecoarr` al hacer push a `main`.

Normas:

- Una migración nueva siempre se encadena a la última; nunca se edita una ya publicada.
- Si cambias un contrato de `docs/API.md`, actualiza el documento en el mismo PR.
- Sin secretos en el repo ni en los tests (los tests usan `backend/tests/secretos_test.toml` con valores falsos).

## Estructura del repositorio

```
.
├── README.md                 este fichero
├── Dockerfile                imagen única (GUI + Python + Postgres 17 + s6-overlay)
├── compose.example.yaml      ejemplo de despliegue en el NAS (no aplicado)
├── ecoarr.example.toml       plantilla del fichero de secretos (sin valores)
├── docker/                   servicios s6 y scripts de arranque → docker/README.md
├── backend/                  API y worker (FastAPI) → backend/README.md
│   ├── ecoarr/
│   │   ├── main.py           app FastAPI: /api/v1 y GUI estática
│   │   ├── config.py         variables ECOARR_*
│   │   ├── secretos.py       lectura del TOML de secretos
│   │   ├── ajustes_app.py    ajustes de sistema.ajuste con defectos
│   │   ├── auth/             contraseñas, sesiones, tokens, ámbitos
│   │   ├── api/v1/           routers del núcleo
│   │   ├── jobs/             cola, registro de trabajos, worker
│   │   ├── models/ schemas/  tablas (SQLAlchemy) y modelos de la API (Pydantic)
│   │   ├── catalogo/         TMDB, TVDB, búsqueda, alias, parser, numeración
│   │   ├── indexadores/      gobernador, huella, adaptadores, plantillas, RSS
│   │   ├── decision/         selección de releases
│   │   ├── descargas/        Transmission, seguimiento, importación, Plex, seed
│   │   └── subtitulos/       búsqueda de subtítulos
│   ├── migrations/           Alembic
│   └── tests/                pytest por módulo
├── web/                      GUI SvelteKit (PR #2) → web/README.md
├── docs/                     plan y contratos → docs/README.md
└── .github/workflows/ci.yml  tests, migraciones e imagen
```

## Estado y pendientes

Hecho y con tests (175 en verde): núcleo, catálogo con mapa de temporadas, indexadores y gobernador, decisión, descargas, importación y subtítulos, contenedor único y CI. La GUI está en su propio PR.

Pendiente antes de sustituir al ecosistema actual (detalle en [docs/PLAN.md](docs/PLAN.md) y [docs/INDEXADORES.md](docs/INDEXADORES.md#pendiente-antes-de-la-primera-consulta-real)):

- Confirmar la huella de Prowlarr byte a byte con una captura antes de la primera consulta real a HD-Olimpo y PuntoTorrent.
- Ejecutar el importador en el NAS ([docs/IMPORTAR.md](docs/IMPORTAR.md)): primero `--simular`, revisar el informe de no casadas.
- Usar el mapa de temporadas al casar releases de anime con episodios.
- Duración real de las obras para el límite de MB/min, formatos de nombre de Sonarr/Radarr y pantalla de importación manual.
- Cambio con vuelta atrás: parar las apps viejas (compose intacto) y que Eco ARR tome el control. Requiere OK explícito.
