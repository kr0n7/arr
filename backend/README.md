# backend · API y worker de Eco ARR

Paquete Python `ecoarr` (3.13): FastAPI + SQLAlchemy async + asyncpg, migraciones con Alembic, cola de trabajos sobre PostgreSQL. Visión general: [README raíz](../README.md). Contratos: [docs/API.md](../docs/API.md).

## Desarrollo

```bash
cd backend
python3.13 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
# Postgres local: rol ecoarr y bases ecoarr (desarrollo) y ecoarr_test (tests)
export ECOARR_BD_URL=postgresql+asyncpg://ecoarr:ecoarr@localhost:5432/ecoarr
export ECOARR_SECRETOS=$HOME/ecoarr-secretos.toml   # copia de ../ecoarr.example.toml, fuera del repo
alembic upgrade head
uvicorn ecoarr.main:app --reload --port 8080   # API en http://localhost:8080/api/docs
python -m ecoarr.worker                        # worker de la cola
```

Postgres de usar y tirar para desarrollo:

```bash
docker run -d --name pg-ecoarr -p 5432:5432 -e POSTGRES_USER=ecoarr -e POSTGRES_PASSWORD=ecoarr -e POSTGRES_DB=ecoarr postgres:17
docker exec pg-ecoarr createdb -U ecoarr ecoarr_test
```

## Tests

```bash
export ECOARR_BD_URL=postgresql+asyncpg://ecoarr:ecoarr@localhost:5432/ecoarr_test
alembic upgrade head && alembic check   # lo mismo que CI
pytest -q                               # vacía y migra ecoarr_test al empezar
```

| Carpeta | Cubre |
|---|---|
| `tests/test_api.py`, `test_auth.py` | Endpoints del núcleo, sesión, CSRF, tokens y ámbitos |
| `tests/test_cola.py` | Cola, reintentos y periódicos |
| `tests/test_gobernador.py` | Presupuestos, intervalo, pausa y presupuesto global |
| `tests/catalogo/` | Búsqueda, parser, emparejamiento, TVDB y numeración de temporadas |
| `tests/indexadores/` | HD-Olimpo, indexadores web y plantillas (fixtures en `fixtures/`), trabajos |
| `tests/decision/` | Selección de releases |
| `tests/descargas/` | Transmission, qBittorrent, selección de cliente, seguimiento, importación y seed |
| `tests/test_clientes_descarga.py` | API de clientes de descarga |
| `tests/importar/` | Importador desde Sonarr/Radarr/Prowlarr/Seerr |
| `tests/subtitulos/` | Búsqueda de subtítulos |

Ningún test sale a la red: todo va con `httpx.MockTransport`. Los secretos de prueba están en `tests/secretos_test.toml` (valores falsos).

## Dónde va cada cosa

- Router nuevo: en su módulo, añadido a `ROUTERS` en `ecoarr/api/v1/__init__.py`. Ámbitos con `Depends(requiere("lectura"|"peticiones"|"admin"))`.
- Trabajo nuevo: `@trabajo("modulo.accion")` o `@periodico(..., cada_segundos=N)` de `ecoarr.jobs.registro`, en un módulo listado en `MODULOS_TRABAJOS`.
- Acceso a un indexador: siempre dentro de `async with reservar(...)` del gobernador.
- Ajuste editable nuevo: defecto en `ecoarr/ajustes_app.py`. Credencial nueva: sección en el fichero de secretos y en `../ecoarr.example.toml`.

## Migraciones

Una nueva solo se encadena a la última; nunca se edita una ya publicada:

```bash
alembic revision --autogenerate -m "descripcion"
```

## Contenedor

Ver [docker/README.md](../docker/README.md). Construcción desde la raíz: `docker build -t ecoarr .` (`--build-arg REGISTRO=mirror.gcr.io/library` si Docker Hub limita). Medido en local (vacío, en reposo): ~145 MiB de RAM para los tres procesos; imagen ~880 MB.
