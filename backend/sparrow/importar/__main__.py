"""python -m sparrow.importar --sonarr X --radarr Y --prowlarr Z --seerr W [--simular]

Pensado para ejecutarse dentro del contenedor, con las BBDD del stack actual
montadas en solo lectura y la base de datos ya migrada (alembic upgrade head).
Importa también los clientes de descarga (Transmission/qBittorrent) y sus mapeos de rutas.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

from sparrow import db
from sparrow.catalogo import dependencias
from sparrow.catalogo.servicio import AliasEnMemoria, Catalogo
from sparrow.config import ajustes
from sparrow.secretos import SecretoFaltante

from .fuentes import ErrorFuente
from .nucleo import Importador, Opciones, resumen


def _par(valor: str) -> tuple[str, str]:
    if "=" not in valor:
        raise argparse.ArgumentTypeError(f"se esperaba A=B: {valor}")
    a, b = valor.split("=", 1)
    return a, b


def argumentos(argv: list[str] | None = None) -> argparse.Namespace:
    datos = Path(ajustes().datos) / "importacion"
    p = argparse.ArgumentParser(prog="python -m sparrow.importar", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sonarr", type=Path, help="sonarr.db")
    p.add_argument("--radarr", type=Path, help="radarr.db")
    p.add_argument("--prowlarr", type=Path, help="prowlarr.db")
    p.add_argument("--seerr", type=Path, help="db.sqlite3 de Seerr")
    p.add_argument("--simular", action="store_true", help="hace todo y lo deshace al final; no escribe ficheros")
    p.add_argument("--ruta", type=_par, action="append", metavar="SONARR=AQUI",
                   help="mapeo de rutas: carpeta vista por Sonarr/Radarr = carpeta vista por este contenedor "
                        "(p. ej. /data=/media). Repetible; sin mapeo se usan tal cual")
    p.add_argument("--sin-comprobar-disco", action="store_true",
                   help="importa ficheros aunque no se vean en disco (por defecto se saltan y se informan)")
    p.add_argument("--secretos-salida", type=Path, default=datos / "secretos-importados.toml",
                   help="TOML donde se añaden las credenciales de Prowlarr y de los clientes de descarga "
                        "(0600; solo claves que falten)")
    p.add_argument("--credenciales", type=Path, default=datos / "usuarios.txt",
                   help="contraseñas iniciales de los usuarios creados desde Seerr (0600)")
    p.add_argument("--usuario", type=_par, action="append", metavar="SEERR=SPARROW",
                   help="renombra un usuario de Seerr (p. ej. ana=admin para unirlo al admin existente)")
    p.add_argument("--dias-grabs", type=int, default=30,
                   help="adopta grabs sin importar de los últimos N días (0 = ninguno)")
    p.add_argument("--escanear-peliculas", action="append", metavar="RAIZ", nargs="?", const="",
                   help="recorre RAIZ en disco (con subcarpetas) y registra las películas que Radarr no conoce. "
                        "Repetible; sin valor = la carpeta de películas configurada")
    p.add_argument("--refrescar-tmdb", action="store_true",
                   help="vuelve a pedir a TMDB las series ya importadas (recalcula el mapa de temporadas)")
    p.add_argument("--informe", type=Path, help="guarda el informe completo en JSON")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args(argv)
    if not any((a.sonarr, a.radarr, a.prowlarr, a.seerr, a.escanear_peliculas)):
        p.error("indica al menos una fuente")
    return a


async def principal(a: argparse.Namespace) -> int:
    op = Opciones(
        sonarr=a.sonarr, radarr=a.radarr, prowlarr=a.prowlarr, seerr=a.seerr, simular=a.simular,
        rutas=a.ruta or [], comprobar_disco=not a.sin_comprobar_disco,
        secretos_salida=a.secretos_salida, credenciales_salida=a.credenciales,
        mapa_usuarios=dict(a.usuario or []), dias_grabs=a.dias_grabs,
        escanear_peliculas=a.escanear_peliculas or [], refrescar_tmdb=a.refrescar_tmdb,
    )
    try:
        tmdb = dependencias.cliente_tmdb()
    except SecretoFaltante:
        print("Falta [tmdb] token en el fichero de secretos", file=sys.stderr)
        return 2
    try:
        async with db.fabrica()() as s:
            inf = await Importador(s, Catalogo(tmdb, AliasEnMemoria()), op).ejecutar()
    except ErrorFuente as e:
        print(f"Error de lectura: {e}", file=sys.stderr)
        return 2
    finally:
        await tmdb.cerrar()
        await db.cerrar()
    print(resumen(inf))
    if a.informe:
        a.informe.parent.mkdir(parents=True, exist_ok=True)
        a.informe.write_text(json.dumps(inf.dict(), ensure_ascii=False, indent=2, default=str), "utf-8")
        print(f"\nInforme: {a.informe}")
    if not a.simular and inf.usuarios and any(u["resultado"] == "creado" for u in inf.usuarios):
        print(f"Contraseñas iniciales en {a.credenciales} (cámbialas al entrar)")
    return 0


def main(argv: list[str] | None = None) -> int:
    a = argumentos(argv)
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING, format="%(levelname)s %(message)s")
    return asyncio.run(principal(a))


if __name__ == "__main__":
    sys.exit(main())
