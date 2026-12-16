# Instalación

Sparrow se distribuye como **una imagen Docker** con todo dentro: PostgreSQL 17, la API, el worker y la GUI. No necesita otros contenedores.

## Requisitos

- Docker 20.10+ con Compose v2. Imagen pública `ghcr.io/kr0n7/sparrow` para `linux/amd64` y `linux/arm64` (Docker elige la tuya).
- Unos **768 MB de RAM** de límite para el contenedor (en reposo usa ~150 MiB; los picos son búsquedas e importaciones).
- Un **token de lectura de TMDB** (gratuito: themoviedb.org → Ajustes → API → «Token de acceso de lectura»).
- Un cliente de descargas accesible por red: **Transmission** (RPC) o **qBittorrent** (Web UI activada).
- Descargas y biblioteca en el **mismo sistema de ficheros**, montadas en el contenedor: la importación usa enlaces duros (no copia ni mueve) para que el torrent siga sembrando desde la carpeta de descargas.
- Opcional: clave de TVDB (numeración oficial de temporadas), cuenta de OpenSubtitles, token de Plex.

## 1. Preparar la carpeta

```bash
mkdir -p sparrow/data && cd sparrow
curl -fsSL -o compose.yaml https://raw.githubusercontent.com/kr0n7/arr/HEAD/compose.example.yaml
curl -fsSL -o secretos.toml https://raw.githubusercontent.com/kr0n7/arr/HEAD/sparrow.example.toml
chmod 600 secretos.toml
```

No hace falta clonar el repositorio: la imagen es pública y trae todo.

## 2. Fichero de secretos

`secretos.toml` guarda **todas las credenciales**; la base de datos no guarda ninguna. Rellena al menos:

```toml
[tmdb]
token = "eyJ..."            # obligatorio
```

y añade una sección por cada cliente de descargas e indexador que vayas a usar (el nombre de la sección lo eliges tú y lo indicas al darlo de alta en la GUI):

```toml
[transmission]
usuario = "..."
password = "..."

[mi_tracker]
token = "..."               # indexador por API
```

Detalle de todas las secciones: [CONFIGURACION.md](CONFIGURACION.md#fichero-de-secretos). El fichero se monta de solo lectura en `/run/secrets/sparrow.toml` y se relee al probar un cliente o al arrancar.

## 3. Compose

[`compose.example.yaml`](../compose.example.yaml) trae un servicio único. Lo que hay que ajustar:

```yaml
services:
  sparrow:
    image: ghcr.io/kr0n7/sparrow:latest
    container_name: sparrow
    restart: unless-stopped
    ports:
      - "8080:8080"
    environment:
      TZ: Europe/Madrid
      PUID: "1000"            # usuario con permiso de lectura y escritura en descargas y biblioteca
      PGID: "1000"
      # PGIDS_EXTRA: "1001"   # grupos extra, separados por comas
    volumes:
      - ./data:/data                                   # PostgreSQL y datos persistentes
      - ./secretos.toml:/run/secrets/sparrow.toml:ro   # credenciales
      - /srv/media:/media                              # descargas y biblioteca (mismo sistema de ficheros)
    mem_limit: 768m
```

**Rutas.** Sparrow necesita ver las descargas y la biblioteca. Lo más sencillo es montar la carpeta común (p. ej. `/srv/media` con `downloads/`, `peliculas/` y `series/` dentro) en una sola ruta del contenedor. Si el cliente de descargas ve esas mismas carpetas con otra ruta (p. ej. `/downloads`), se indica en el **mapeo de rutas** del cliente, no hace falta cambiar los montajes.

**Permisos.** `PUID`/`PGID` deben poder leer las descargas y escribir en la biblioteca. Para crear enlaces duros de ficheros de otro usuario, el kernel (`protected_hardlinks`) exige además permiso de escritura sobre el fichero: si el cliente de descargas crea ficheros `664` con su grupo, añade ese grupo en `PGIDS_EXTRA`.

## 4. Arrancar

```bash
docker compose up -d
docker compose logs -f sparrow
```

En el primer arranque el contenedor inicializa PostgreSQL en `/data/postgres`, crea la base y aplica las migraciones. Salud: `GET http://<servidor>:8080/api/v1/sistema/salud`.

## 5. Primer uso

1. Abre `http://<servidor>:8080`. Si no hay usuarios, la GUI ofrece crear el **primer administrador** (alternativa: `SPARROW_ADMIN_USUARIO` y `SPARROW_ADMIN_PASSWORD` en el primer arranque).
2. **Cuenta › Clientes de descarga › Añadir**: tipo, URL, sección de secretos, carpetas y etiquetas por tipo de obra y, si hace falta, mapeo de rutas. Pulsa **Probar**.
3. **Cuenta › Carpetas de la biblioteca**: dónde van películas, series y (opcional) anime, con rutas del contenedor.
4. **Cuenta › Indexadores › Añadir**: tipo, URL, sección de secretos, perfil de huella y límites. Pulsa **Probar** y mira el resultado en los eventos.
5. Busca una película o serie y pídela.

¿Vienes de Sonarr, Radarr, Prowlarr y Seerr? Antes del paso 2, ejecuta el importador: trae obras, ficheros, indexadores, clientes de descarga, usuarios y peticiones. Ver [IMPORTAR.md](IMPORTAR.md).

## Acceso desde fuera

Sparrow está pensado para red local. Para exponerlo, ponlo detrás de un proxy inverso con HTTPS o de una VPN, y:

- `SPARROW_COOKIE_SECURE=1` (cookie solo por HTTPS).
- `SPARROW_PROXIES_CONFIANZA=<ip del proxy>` para que el límite de intentos de login vea la IP real del cliente (`X-Forwarded-For`).

## Etiquetas de la imagen

| Etiqueta | Qué es |
|---|---|
| `latest` | Lo último publicado |
| `X.Y.Z`, `X.Y`, `X` | Versiones (`X` a partir de la 1.0) |
| `sha-xxxxxxx` | Un cambio concreto |

Para producción, fija `X.Y` o `X.Y.Z` en el compose y actualiza cuando quieras.

## Construir la imagen

```bash
git clone https://github.com/kr0n7/arr && cd arr
docker build -t sparrow:local .
# varias arquitecturas: docker buildx build --platform linux/amd64,linux/arm64 -t sparrow:local .
```

## Actualizar

```bash
docker compose pull && docker compose up -d
```

Las migraciones de base de datos se aplican solas al arrancar. Antes de una actualización grande, haz copia de seguridad.

## Copias de seguridad

Todo el estado está en `/data` (PostgreSQL y sesiones de los indexadores web) y en el fichero de secretos. Copia en caliente de la base:

```bash
docker exec -u postgres sparrow pg_dump -h /run/postgresql sparrow > sparrow.sql
```

Restaurar: contenedor parado, `/data` vacío, arrancar (crea la base vacía), `docker exec -i -u postgres sparrow psql -h /run/postgresql sparrow < sparrow.sql`.

## Postgres externo

`SPARROW_PG_INTERNO=0` y `SPARROW_BD_URL=postgresql+asyncpg://usuario:clave@host:5432/base`. El contenedor no arranca su PostgreSQL y solo aplica las migraciones. La base necesita la extensión `pg_trgm` (la primera migración la crea si el usuario tiene permiso).

## Compatibilidad con versiones anteriores

Las instalaciones creadas con el nombre anterior de la aplicación (EcoARR) siguen funcionando al cambiar a la imagen `sparrow`:

- Las variables `ECOARR_*` se aceptan si no está la `SPARROW_*` equivalente.
- Si no existe `/run/secrets/sparrow.toml`, se lee `/run/secrets/ecoarr.toml`.
- La base interna `ecoarr` y su rol se renombran a `sparrow` en el primer arranque, con los mismos datos.
- Los tokens `eco_…`, la cookie de sesión anterior y la cabecera `X-Requested-With: ecoarr` siguen valiendo.
- Los torrents con etiqueta `ecoarr` se siguen reconociendo como propios.
- La imagen `ecoarr` ya no se publica: usa `ghcr.io/kr0n7/sparrow`.
