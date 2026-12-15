"""Aviso a Plex para que escanee solo la carpeta importada."""
from __future__ import annotations

import httpx


async def refrescar(url: str, token: str, seccion: int, ruta: str,
                    transporte: httpx.AsyncBaseTransport | None = None) -> None:
    async with httpx.AsyncClient(transport=transporte, timeout=15.0) as c:
        r = await c.get(f"{url.rstrip('/')}/library/sections/{seccion}/refresh",
                        params={"path": ruta}, headers={"X-Plex-Token": token})
        r.raise_for_status()
