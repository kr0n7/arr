# Eco ARR · backend

Contratos (API, modelos, cola, gobernador): [`../docs/API.md`](../docs/API.md).

## Desarrollo

```bash
cd backend
python3.13 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
# Postgres local con usuario/clave ecoarr y bases ecoarr y ecoarr_test
alembic upgrade head
uvicorn ecoarr.main:app --reload --port 8080   # API en http://localhost:8080/api/docs
python -m ecoarr.worker                        # worker de la cola
pytest                                         # usa ecoarr_test (la vacía y migra al empezar)
```

Nueva migración (solo encadenada a la última, nunca editar una ya publicada):

```bash
alembic revision --autogenerate -m "descripcion"
```

## Contenedor

```bash
docker build -t ecoarr .          # desde la raíz del repo
docker run -p 8080:8080 -v ecoarr-data:/data -v ./secretos.toml:/run/secrets/ecoarr.toml:ro ecoarr
```

Dentro corren `postgres` (17, solo socket unix, sin TCP), `app` (uvicorn :8080) y `worker`, gestionados por s6-overlay.
Al arrancar se inicializa el clúster en `/data/postgres` si no existe y se aplica `alembic upgrade head`.
Postgres externo: `ECOARR_PG_INTERNO=0` y `ECOARR_BD_URL=postgresql+asyncpg://...`.
Si Docker Hub limita las descargas: `--build-arg REGISTRO=mirror.gcr.io/library`.

Medido en local (vacío, en reposo): ~145 MiB de RAM para los tres procesos; imagen ~880 MB.
