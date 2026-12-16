# docker · arranque del contenedor

Una imagen ([`../Dockerfile`](../Dockerfile)) con tres procesos supervisados por [s6-overlay](https://github.com/just-containers/s6-overlay) v3. Uso y configuración: [docs/INSTALACION.md](../docs/INSTALACION.md).

## Servicios (`s6-rc.d/`)

Orden de arranque: `init-datos` → `postgres` → `migrar` → `app` y `worker`.

| Servicio | Tipo | Qué hace |
|---|---|---|
| `init-datos` | oneshot | Prepara `/data` y `/run/postgresql`. Si no existe, inicializa el clúster en `/data/postgres` (UTF-8, `peer` local, sin TCP, memoria contenida: `shared_buffers=64MB`, `max_connections=30`) |
| `postgres` | longrun | PostgreSQL 17 como usuario `postgres`, solo socket unix `/run/postgresql` |
| `migrar` | oneshot | Espera a Postgres, crea rol y base `sparrow` si faltan (o renombra los de una instalación anterior, `ecoarr`) y aplica `alembic upgrade head` |
| `app` | longrun | `uvicorn sparrow.main:app` en `0.0.0.0:${SPARROW_PUERTO:-8080}` como usuario `sparrow` (uid 1000, o `PUID`/`PGID`) |
| `worker` | longrun | `python -m sparrow.worker`: cola de trabajos y tareas periódicas |

`user/contents.d/` declara qué servicios entran en el arranque. Los scripts de los oneshot están en `scripts/`; todos los servicios cargan antes `scripts/entorno`, que acepta las variables `ECOARR_*` de instalaciones anteriores y pone la URL del Postgres interno si no se indica otra.

Con `SPARROW_PG_INTERNO=0` no se inicializa ni arranca el Postgres interno (`postgres` queda en `sleep infinity`) y `migrar` solo aplica las migraciones contra `SPARROW_BD_URL`.

Si un servicio de la etapa 2 falla, el contenedor se detiene (`S6_BEHAVIOUR_IF_STAGE2_FAILS=2`) para que Docker lo reinicie.

## Usuario (`PUID`, `PGID`, `PGIDS_EXTRA`)

`init-datos` ajusta el usuario `sparrow` antes de arrancar nada: `PUID` (uid), `PGID` (grupo principal; si ya existe un grupo con ese gid, se usa) y `PGIDS_EXTRA` (gids adicionales separados por comas). Ejemplo: si el cliente de descargas escribe ficheros `664` con su propio grupo, añade ese gid en `PGIDS_EXTRA`, porque `protected_hardlinks` exige permiso de escritura para enlazarlos. Lo usan la API, el worker, las migraciones y el importador (`s6-setuidgid sparrow`).

## Imagen

Stages del `Dockerfile`:

1. `web` (node:22-slim): compila la GUI si existe `web/package.json`; si no, la imagen sale sin GUI.
2. `py` (python:3.13-slim-trixie): venv con el paquete `sparrow` en `/opt/venv`.
3. Final (postgres:17-trixie): copia Python 3.13 y el venv, instala s6-overlay (amd64 y arm64) y ffmpeg (ffprobe), crea el usuario `sparrow`.

Argumentos: `REGISTRO` (por defecto `docker.io/library`; `mirror.gcr.io/library` si Docker Hub limita), `PG_MAJOR` (17), `S6_VERSION`.

Volumen `/data`, puerto 8080, healthcheck contra `/api/v1/sistema/salud`.

## Depurar

```bash
docker exec -it sparrow bash
docker exec -u postgres sparrow psql -h /run/postgresql sparrow   # consola SQL
docker exec sparrow s6-rc -a list                                 # servicios activos
```
