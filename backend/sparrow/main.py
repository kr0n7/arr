import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from sparrow import __version__, errores
from sparrow.api.v1 import construir
from sparrow.auth import seguridad as seg
from sparrow.config import ajustes
from sparrow.db import cerrar, fabrica
from sparrow.jobs import registro
from sparrow.models import Usuario

log = logging.getLogger("sparrow")


async def crear_admin_inicial() -> None:
    cfg = ajustes()
    if not (cfg.admin_usuario and cfg.admin_password):
        return
    async with fabrica()() as s:
        if (await s.execute(select(func.count()).select_from(Usuario))).scalar_one():
            return
        s.add(Usuario(usuario=cfg.admin_usuario, password_hash=seg.hash_password(cfg.admin_password), rol="admin"))
        await s.commit()
        log.info("admin inicial %s creado", cfg.admin_usuario)


@asynccontextmanager
async def ciclo(app: FastAPI):
    await crear_admin_inicial()
    yield
    await cerrar()


def crear_app() -> FastAPI:
    registro.cargar_modulos()  # para que /trabajos/tipos y POST /trabajos conozcan los tipos
    app = FastAPI(
        title="Sparrow",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=ciclo,
        description="API de Sparrow. Autenticación: cookie de sesión (GUI) o `Authorization: Bearer spw_...`.",
    )
    errores.registrar(app)
    app.include_router(construir())

    web = Path(ajustes().web_dir)
    if web.is_dir():
        indice = web / "index.html"
        app.mount("/_app", StaticFiles(directory=web / "_app", check_dir=False), name="app-assets")

        @app.get("/{ruta:path}", include_in_schema=False)
        async def spa(ruta: str):
            if ruta.startswith("api/"):
                from sparrow.errores import no_encontrado
                raise no_encontrado("ruta")
            f = (web / ruta).resolve()
            if ruta and f.is_file() and f.is_relative_to(web.resolve()):
                return FileResponse(f)
            return FileResponse(indice)

    return app


app = crear_app()
