"""Aviso a Plex para que escanee solo la carpeta importada."""
from __future__ import annotations

from pathlib import PurePosixPath

import httpx


def ruta_para_plex(ruta: str, rutas: dict | None) -> str:
    """Ruta de Eco ARR → ruta como la ve Plex. `rutas` = {"local": "/volume1/plex", "remota": "/data"}
    (local = Eco ARR, remota = Plex). Sin mapeo, la ruta va tal cual."""
    if not rutas or not rutas.get("local") or rutas.get("remota") is None:
        return ruta
    local, remota = rutas["local"].rstrip("/"), rutas["remota"].rstrip("/")
    if ruta == local or ruta.startswith(local + "/"):
        return str(PurePosixPath(remota or "/") / ruta[len(local):].lstrip("/")) if ruta != local else (remota or "/")
    return ruta


async def refrescar(url: str, token: str, seccion: int, ruta: str,
                    transporte: httpx.AsyncBaseTransport | None = None) -> None:
    async with httpx.AsyncClient(transport=transporte, timeout=15.0) as c:
        r = await c.get(f"{url.rstrip('/')}/library/sections/{seccion}/refresh",
                        params={"path": ruta}, headers={"X-Plex-Token": token})
        r.raise_for_status()
