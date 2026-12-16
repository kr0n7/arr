"""Cliente HTTP de indexadores: huella + gobernador + cookies.

Toda petición sale por `ClienteIndexador.peticion`, que:
  1. aplica el jitter del perfil usuario (fuera del gobernador),
  2. entra en `reservar(indexador_id, tipo, origen)` del núcleo (límites y registro),
  3. envía con las cabeceras de la huella y las cookies de la sesión.
"""
from __future__ import annotations

import asyncio
import random
from contextlib import AbstractAsyncContextManager
from typing import Any, Awaitable, Callable, Protocol

import httpx

from .huella import Huella
from .modelos import ConfigIndexador, Origen, TipoLlamada
from .sesiones import AlmacenSesiones


class LlamadaReservada(Protocol):
    codigo_http: int | None
    detalle: str | None


# Firma de sparrow.indexadores.gobernador.reservar con la sesión ya ligada:
#   functools.partial(reservar, sesion)
Reservar = Callable[..., AbstractAsyncContextManager[Any]]
Dormir = Callable[[float], Awaitable[None]]

TIMEOUT = httpx.Timeout(100.0)  # Prowlarr: 100 s por defecto


class ClienteIndexador:
    def __init__(
        self,
        cfg: ConfigIndexador,
        huella: Huella,
        reservar: Reservar,
        sesiones: AlmacenSesiones,
        transporte: httpx.AsyncBaseTransport | None = None,
        dormir: Dormir = asyncio.sleep,
        azar: random.Random | None = None,
    ) -> None:
        self.cfg = cfg
        self.huella = huella
        self.reservar = reservar
        self.sesiones = sesiones
        self.dormir = dormir
        self.azar = azar or random.Random()
        self._http = httpx.AsyncClient(
            http2=huella.http2 and transporte is None,
            transport=transporte,
            timeout=TIMEOUT,
            follow_redirects=False,
            headers={},  # sin cabeceras por defecto de httpx salvo las de la huella
        )
        # httpx añade User-Agent/Accept/Accept-Encoding/Connection por defecto: se
        # sustituyen por los de la huella y se quitan los que Prowlarr no manda.
        self._http.headers.clear()

    async def cerrar(self) -> None:
        await self._http.aclose()

    @property
    def cookies(self) -> dict[str, str]:
        return self.sesiones.leer(self.cfg.id)

    def guardar_cookies(self, nuevas: dict[str, str], reemplazar: bool = False) -> None:
        base = {} if reemplazar else self.sesiones.leer(self.cfg.id)
        base.update(nuevas)
        self.sesiones.guardar(self.cfg.id, base)

    async def peticion(
        self,
        metodo: str,
        url: str,
        *,
        tipo: TipoLlamada,
        origen: Origen,
        cabeceras: dict[str, str] | None = None,
        datos: dict[str, str] | list[tuple[str, str]] | None = None,
        con_cookies: bool = True,
        seguir_redirecciones: bool = False,
        referer: str | None = None,
    ) -> httpx.Response:
        if self.huella.jitter_segundos > 0:
            await self.dormir(self.azar.uniform(0, self.huella.jitter_segundos))

        h = dict(self.huella.cabeceras)
        ref = referer if referer is not None else self.huella.referer
        if ref:
            h["Referer"] = ref
        if cabeceras:
            h.update(cabeceras)
        cookies = self.cookies if con_cookies else {}
        if cookies:
            h["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())

        async with self.reservar(self.cfg.id, tipo=tipo.value, origen=origen.value) as llamada:
            r = await self._enviar(metodo, url, h, datos, seguir_redirecciones)
            try:
                llamada.codigo_http = r.status_code
            except AttributeError:
                pass
        # Las cookies que fije el servidor se acumulan en la sesión.
        nuevas = {c.name: c.value for c in r.cookies.jar} if r.cookies else {}
        for resp in r.history:
            nuevas.update({c.name: c.value for c in resp.cookies.jar})
        if nuevas and con_cookies:
            self.guardar_cookies(nuevas)
        return r

    async def _enviar(self, metodo, url, h, datos, seguir) -> httpx.Response:
        req = self._http.build_request(metodo, url, headers=h, data=datos)
        # build_request mete Host/Content-Length (normales) y, si no hay huella
        # que los fije, los por defecto de httpx; se eliminan estos últimos.
        for clave in ("accept", "connection"):
            if clave not in {k.lower() for k in h}:
                req.headers.pop(clave, None)
        try:
            return await self._http.send(req, follow_redirects=seguir)
        finally:
            self._http.cookies.clear()  # las cookies las gestiona AlmacenSesiones
