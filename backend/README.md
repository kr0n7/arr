# backend · API y worker de Sparrow

Paquete Python `sparrow` (3.13): FastAPI + SQLAlchemy async + asyncpg, migraciones con Alembic, cola de trabajos sobre PostgreSQL. Visión general: [README raíz](../README.md). Contratos: [docs/API.md](../docs/API.md).

## Desarrollo

```bash
cd backend
python3.13 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
# Postgres local: rol sparrow y bases sparrow (desarrollo) y sparrow_test (tests)
export SPARROW_BD_URL=postgresql+asyncpg://sparrow:sparrow@localhost:5432/sparrow
export SPARROW_SECRETOS=$HOME/sparrow-secretos.toml   # copia de ../sparrow.example.toml, fuera del repo
alembic upgrade head
uvicorn sparrow.main:app --reload --port 8080   # API en http://localhost:8080/api/docs
python -m sparrow.worker                        # worker de la cola
```

Postgres de usar y tirar para desarrollo:

```bash
docker run -d --name pg-sparrow -p 5432:5432 -e POSTGRES_USER=sparrow -e POSTGRES_PASSWORD=sparrow -e POSTGRES_DB=sparrow postgres:17
docker exec pg-sparrow createdb -U sparrow sparrow_test
```

## Tests

```bash
export SPARROW_BD_URL=postgresql+asyncpg://sparrow:sparrow@localhost:5432/sparrow_test
alembic upgrade head && alembic check   # lo mismo que CI
pytest -q                               # vacía y migra la base de tests al empezar
```

| Carpeta | Cubre |
|---|---|
| `tests/test_api.py`, `test_auth.py` | Endpoints del núcleo, sesión, CSRF, tokens, ámbitos y compatibilidad con el nombre anterior |
| `tests/test_cola.py` | Cola, reintentos y periódicos |
| `tests/test_gobernador.py` | Presupuestos, intervalo, pausa y presupuesto global |
| `tests/test_migracion_clientes.py` | Conversión de la configuración antigua en un cliente de descargas |
| `tests/catalogo/` | Búsqueda, parser, emparejamiento, TVDB y numeración de temporadas |
| `tests/indexadores/` | Indexadores API y web, plantillas (fixtures en `fixtures/`), trabajos |
| `tests/decision/` | Selección de releases |
| `tests/descargas/` | Clientes (Transmission y qBittorrent), seguimiento, importación, carpetas y seed |
| `tests/subtitulos/` | Búsqueda de subtítulos |

Ningún test sale a la red: todo va con `httpx.MockTransport`. Los secretos de prueba están en `tests/secretos_test.toml` (valores falsos).

## Dónde va cada cosa

- Router nuevo: en su módulo, añadido a `ROUTERS` en `sparrow/api/v1/__init__.py`. Ámbitos con `Depends(requiere("lectura"|"peticiones"|"admin"))`.
- Trabajo nuevo: `@trabajo("modulo.accion")` o `@periodico(..., cada_segundos=N)` de `sparrow.jobs.registro`, en un módulo listado en `MODULOS_TRABAJOS`.
- Acceso a un indexador: siempre dentro de `async with reservar(...)` del gobernador.
- Cliente de descargas nuevo: clase que cumpla `ClienteTorrent` y entrada en `TIPOS` de `sparrow/descargas/cliente.py` (más el valor en el check de `descargas.cliente`).
- Ajuste editable nuevo: defecto en `sparrow/ajustes_app.py`. Credencial nueva: sección en el fichero de secretos y en `../sparrow.example.toml`.

## Migraciones

Una nueva solo se encadena a la última; nunca se edita una ya publicada:

```bash
alembic revision --autogenerate -m "descripcion"
```

## Contenedor

Ver [docker/README.md](../docker/README.md). Construcción desde la raíz: `docker build -t sparrow .` (`--build-arg REGISTRO=mirror.gcr.io/library` si Docker Hub limita). Medido en local (vacío, en reposo): ~145 MiB de RAM para los tres procesos; imagen ~880 MB.
