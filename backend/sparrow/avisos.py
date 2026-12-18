"""Avisos a Home Assistant: notificaciones al móvil vía su API REST.

Se llama al servicio notify configurado (el mismo que usan los avisos del
NAS). El token de larga duración se lee en cada aviso del fichero montado en
el contenedor (ajustes().ha_token); nunca va en la base de datos ni en el
repo. Todo es «dispara y olvida»: un fallo se registra y jamás bloquea ni
rompe el trabajo que originó el aviso.
"""
from __future__ import annotations

import logging
from pathlib import Path

import httpx

from sparrow.config import ajustes

log = logging.getLogger(__name__)

SERVICIO_NOTIFY = "notify/mobile_app_iphone_de_javier"


def _token() -> str | None:
    try:
        token = Path(ajustes().ha_token).read_text("utf-8").strip()
    except OSError:
        return None
    return token or None


async def enviar(url_base: str, titulo: str, mensaje: str) -> tuple[bool, str]:
    """POST al servicio notify de Home Assistant. Devuelve (ok, detalle); nunca lanza."""
    token = _token()
    if not token:
        return False, "falta el token de Home Assistant (fichero no montado o vacío)"
    try:
        async with httpx.AsyncClient(timeout=10) as cli:
            r = await cli.post(
                f"{url_base.rstrip('/')}/api/services/{SERVICIO_NOTIFY}",
                headers={"Authorization": f"Bearer {token}"},
                json={"title": titulo, "message": mensaje},
            )
    except Exception as e:  # noqa: BLE001 - HA caído no debe tumbar nada
        return False, f"sin respuesta de Home Assistant: {e}"
    if r.status_code in (200, 201):
        return True, "Home Assistant aceptó el aviso"
    return False, f"Home Assistant respondió {r.status_code}"


async def avisar_peticion_completada(titulo_obra: str, tipo: str, url_base: str) -> None:
    """Aviso de petición completada, pensado para lanzarse como tarea suelta."""
    clase = "Serie" if tipo == "serie" else "Película"
    ok, detalle = await enviar(
        url_base,
        f"Petición completada: {titulo_obra}",
        f"{clase} ya disponible en la biblioteca.",
    )
    if ok:
        log.info("aviso HA enviado: %s", titulo_obra)
    else:
        log.warning("aviso HA no enviado (%s): %s", titulo_obra, detalle)
