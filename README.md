# Sparrow

Gestor de películas y series en un solo contenedor: peticiones, catálogo, búsqueda en indexadores torrent, envío al cliente de descargas, importación a la biblioteca y subtítulos. Sustituye a la combinación habitual de varias aplicaciones (gestor de peticiones, gestor de series, gestor de películas, gestor de indexadores y gestor de subtítulos) por **una aplicación, una base de datos y una interfaz**.

Interfaz en español, pensada primero para el móvil, con API REST y tokens para automatizarla.

## Características

- **Catálogo único TMDB en español** (es-ES, región ES) para películas y series, con alias en varios idiomas. Búsqueda tolerante: sin tildes, con o sin artículo, con año, «temporada 2», `S02`, `2x05` o título original.
- **Temporadas oficiales**: cuando la numeración de TMDB no coincide con la de los indexadores (habitual en anime), un mapa de temporadas por serie, obtenido de TVDB, de los grupos de episodios de TMDB o escrito a mano, traduce en las dos direcciones.
- **Peticiones** de películas, temporadas o episodios sueltos, con aprobación por administrador o automática, y seguimiento en vivo: buscando, descargando, disponible.
- **Indexadores** por API (UNIT3D con token) o por web con plantilla (login por formulario, usuario y contraseña o cookie), con **límite de consultas y de descargas por indexador** (ventana, máximo, pausa mínima), límite global opcional, pausa global y **perfiles de huella** para presentarse ante cada sitio como corresponda.
- **Decisión automática**: descarta formatos de mala calidad, comprueba que el release es la obra correcta (título, año, temporada, episodio), aplica el perfil de calidad y de tamaño y prefiere audio en castellano.
- **Clientes de descarga configurables**: Transmission y qBittorrent, varios a la vez con prioridad, cada uno con sus carpetas y etiquetas por tipo de obra y su mapeo de rutas. Se dan de alta, prueban y editan desde la GUI.
- **Importación sin duplicar espacio**: enlaces duros de la carpeta de descargas a la biblioteca, para que el torrent siga sembrando. Carpetas de películas, series y anime configurables. Formatos de nombre compatibles con Plex, Jellyfin y Emby (`{tmdb-N}`).
- **Seed responsable**: el torrent se quita del cliente solo cuando cumple la regla de seed (ratio o tiempo, general o por indexador) y nunca se tocan torrents que no haya añadido Sparrow.
- **Subtítulos en castellano** cuando el fichero no trae audio ni subtítulos en español (OpenSubtitles, Subtitulamos, Gestdown, Podnapisi).
- **Aviso opcional a Plex** para refrescar la biblioteca.
- **Migración desde el stack anterior**: importa obras, ficheros, vigilancia, descargas en curso, indexadores, clientes de descarga, usuarios y peticiones desde las bases de Sonarr, Radarr, Prowlarr y Seerr/Overseerr/Jellyseerr. Idempotente y con modo ensayo.
- **Usuarios y tokens**: login con usuario y contraseña, roles admin y usuario, tokens de API con ámbito (`lectura`, `peticiones`, `admin`).

## Beneficios frente a un stack de varias aplicaciones

| Stack de varias apps | Sparrow |
|---|---|
| Cada app con su base de datos; el estado de una petición y el de la biblioteca se desincronizan | Una sola base PostgreSQL que leen todos los módulos: lo que ves en la petición es lo que hay en la biblioteca |
| Series en TVDB y películas y peticiones en TMDB; la traducción de ids falla o cae en otra serie | Todo es TMDB. TVDB solo aporta la numeración oficial de temporadas |
| Búsqueda pensada para inglés | Búsqueda y parser de releases pensados para nombres en español |
| Cinco contenedores, cinco interfaces, cinco configuraciones y APIs entre ellas | Un contenedor, una interfaz, una API |
| Límites de indexador repartidos entre apps | Un gobernador único que garantiza el máximo de consultas y descargas por indexador, también ante fallos |
| Memoria: cinco runtimes | ~150 MiB en reposo para API, worker y PostgreSQL |

## Cómo funciona, en corto

```
petición ─▶ búsqueda en indexadores (dentro del límite) ─▶ decisión ─▶ cliente de descargas
        ─▶ seguimiento ─▶ importación por enlace duro a la biblioteca ─▶ subtítulos ─▶ disponible
        ─▶ el torrent sigue sembrando hasta cumplir la regla de seed
```

Detalle de la arquitectura y del flujo completo: [docs/FUNCIONAMIENTO.md](docs/FUNCIONAMIENTO.md).

## Instalación rápida (Docker)

Requisitos: Docker con Compose, unos 768 MB de RAM para el contenedor, un token de lectura de TMDB y un cliente Transmission o qBittorrent accesible por red. Descargas y biblioteca deben estar en el **mismo sistema de ficheros** para los enlaces duros.

```bash
mkdir -p sparrow/data && cd sparrow
curl -fsSL -o compose.yaml https://raw.githubusercontent.com/kr0n7/arr/HEAD/compose.example.yaml    # ajusta rutas, PUID/PGID y puerto
curl -fsSL -o secretos.toml https://raw.githubusercontent.com/kr0n7/arr/HEAD/sparrow.example.toml   # rellena [tmdb] token y lo que uses
chmod 600 secretos.toml
docker compose up -d
```

Abre `http://<servidor>:8080`, crea el primer administrador y, en **Cuenta**, da de alta el cliente de descargas, las carpetas de la biblioteca y los indexadores.

Imagen pública `ghcr.io/kr0n7/sparrow` para `linux/amd64` y `linux/arm64`. Etiquetas: `latest` (lo último publicado), `X.Y.Z`, `X.Y` y `X` (versiones), `sha-xxxxxxx` (cada cambio). Para producción, fija una versión.

Guía completa (requisitos, permisos, proxy inverso, copias de seguridad, actualización): [docs/INSTALACION.md](docs/INSTALACION.md).

## Documentación

| Documento | Contenido |
|---|---|
| [docs/INSTALACION.md](docs/INSTALACION.md) | Instalación con Docker Compose, permisos, primer arranque, actualización y copias de seguridad |
| [docs/CONFIGURACION.md](docs/CONFIGURACION.md) | Variables de entorno, fichero de secretos, ajustes, clientes de descarga y carpetas |
| [docs/FUNCIONAMIENTO.md](docs/FUNCIONAMIENTO.md) | Arquitectura y flujo petición → indexador → cliente → importación → subtítulos |
| [docs/INDEXADORES.md](docs/INDEXADORES.md) | Tipos de indexador, límites, perfiles de huella, plantillas y reglas de decisión |
| [docs/CATALOGO.md](docs/CATALOGO.md) | Catálogo TMDB, búsqueda en español, temporadas oficiales y parser de releases |
| [docs/IMPORTAR.md](docs/IMPORTAR.md) | Migración desde Sonarr, Radarr, Prowlarr y Seerr |
| [docs/API.md](docs/API.md) | API REST: autenticación, endpoints, modelo de datos, cola y gobernador |
| [docker/README.md](docker/README.md) | Servicios del contenedor e imagen |
| [backend/README.md](backend/README.md) | Desarrollo y tests del backend |
| [web/README.md](web/README.md) | Desarrollo de la GUI |

## Estructura del repositorio

```
.
├── Dockerfile               imagen única (GUI + Python + PostgreSQL 17 + s6-overlay)
├── compose.example.yaml     ejemplo de despliegue
├── sparrow.example.toml     plantilla del fichero de secretos (sin valores)
├── docker/                  servicios s6 y scripts de arranque
├── backend/                 API y worker (FastAPI, SQLAlchemy, Alembic)
│   ├── sparrow/             paquete Python (un subpaquete por módulo)
│   ├── migrations/          migraciones de la base de datos
│   └── tests/               pytest, sin red
├── web/                     GUI (SvelteKit, estática)
└── docs/                    documentación
```

## Licencia y créditos

Usa datos de [TMDB](https://www.themoviedb.org/) (este producto usa la API de TMDB pero no está avalado ni certificado por TMDB) y, opcionalmente, de [TheTVDB](https://thetvdb.com/).
