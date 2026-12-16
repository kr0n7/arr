"""Cliente de qBittorrent (Web API v2, qBittorrent 4.1+ y 5.x).

Sesión por cookie (POST /api/v2/auth/login); un 403 significa sesión caducada y se
reintenta una vez tras volver a entrar. Las etiquetas de Sparrow van como tags.
El hash se calcula antes de añadir (del .torrent o del magnet) para detectar duplicados.
"""
from __future__ import annotations

import httpx

from .cliente import ETIQUETA, ErrorCliente, Torrent, hash_magnet, info_hash

ESTADOS = {
    "error": "parado", "missingFiles": "parado", "unknown": "desconocido",
    "pausedUP": "parado", "stoppedUP": "parado", "pausedDL": "parado", "stoppedDL": "parado",
    "queuedUP": "en_cola_seed", "uploading": "sembrando", "stalledUP": "sembrando", "forcedUP": "sembrando",
    "queuedDL": "en_cola", "downloading": "descargando", "stalledDL": "descargando", "metaDL": "descargando",
    "forcedDL": "descargando", "forcedMetaDL": "descargando",
    "checkingUP": "verificando", "checkingDL": "verificando", "checkingResumeData": "verificando",
    "allocating": "descargando", "moving": "verificando",
}


class ErrorQBittorrent(ErrorCliente):
    pass


def torrent_desde_api(t: dict) -> Torrent:
    progreso = float(t.get("progress", 0.0))
    estado = t.get("state", "unknown")
    return Torrent(
        id=t["hash"].lower(),
        hash=t["hash"].lower(),
        nombre=t.get("name", ""),
        estado=ESTADOS.get(estado, "desconocido"),
        progreso=progreso,
        ratio=max(0.0, float(t.get("ratio", 0.0))),
        segundos_seed=int(t.get("seeding_time", 0) or 0),
        carpeta=(t.get("save_path") or "").rstrip("/"),
        etiquetas=[x.strip() for x in (t.get("tags") or "").split(",") if x.strip()],
        error="error de qBittorrent" if estado in ("error", "missingFiles") else None,
        terminado=progreso >= 1.0,
    )


class QBittorrent:
    def __init__(self, url: str, usuario: str | None = None, password: str | None = None,
                 transporte: httpx.AsyncBaseTransport | None = None) -> None:
        self.url = url.rstrip("/")
        self._usuario, self._password = usuario, password
        # Referer igual al origen: qBittorrent rechaza peticiones con Referer/Origin ajenos.
        self._http = httpx.AsyncClient(transport=transporte, timeout=30.0, headers={"Referer": self.url})
        self._dentro = False

    async def cerrar(self) -> None:
        await self._http.aclose()

    async def _login(self) -> None:
        try:
            r = await self._http.post(f"{self.url}/api/v2/auth/login",
                                      data={"username": self._usuario or "", "password": self._password or ""})
        except httpx.HTTPError as e:
            raise ErrorQBittorrent(f"sin conexión con {self.url}: {e}") from e
        if r.status_code == 403:
            raise ErrorQBittorrent("qBittorrent ha bloqueado la IP por demasiados fallos de login")
        if r.status_code >= 400 or r.text.strip() == "Fails.":
            raise ErrorQBittorrent("Credenciales de qBittorrent rechazadas")
        self._dentro = True

    async def _pedir(self, metodo: str, ruta: str, **kw) -> httpx.Response:
        for intento in range(2):
            if not self._dentro:
                await self._login()
            try:
                r = await self._http.request(metodo, f"{self.url}/api/v2/{ruta}", **kw)
            except httpx.HTTPError as e:
                raise ErrorQBittorrent(f"sin conexión con {self.url}: {e}") from e
            if r.status_code == 403 and intento == 0:
                self._dentro = False
                continue
            if r.status_code >= 400:
                raise ErrorQBittorrent(f"{ruta}: HTTP {r.status_code} {r.text[:200]}")
            return r
        raise ErrorQBittorrent("sesión rechazada")

    async def version(self) -> str:
        app = (await self._pedir("GET", "app/version")).text.strip()
        api = (await self._pedir("GET", "app/webapiVersion")).text.strip()
        return f"{app} (api {api})"

    async def anadir(self, *, torrent: bytes | None = None, magnet: str | None = None,
                     carpeta: str | None = None, etiquetas: list[str] | None = None) -> tuple[str, bool]:
        if torrent:
            h = info_hash(torrent)
        elif magnet:
            h = hash_magnet(magnet)
        else:
            raise ValueError("torrent o magnet")
        if await self.torrents([h]):
            return h, True
        datos = {"tags": ",".join(etiquetas or [ETIQUETA]), "paused": "false", "stopped": "false"}
        if carpeta:
            datos["savepath"] = carpeta
        if magnet and not torrent:
            datos["urls"] = magnet
            r = await self._pedir("POST", "torrents/add", data=datos)
        else:
            r = await self._pedir("POST", "torrents/add", data=datos,
                                  files={"torrents": ("sparrow.torrent", torrent, "application/x-bittorrent")})
        if r.text.strip() == "Fails.":
            raise ErrorQBittorrent("qBittorrent no aceptó el torrent")
        return h, False

    async def torrents(self, hashes: list[str] | None = None) -> list[Torrent]:
        params = {"hashes": "|".join(hashes)} if hashes else {}
        r = await self._pedir("GET", "torrents/info", params=params)
        return [torrent_desde_api(t) for t in r.json()]

    async def quitar(self, hash_: str, borrar_datos: bool) -> None:
        await self._pedir("POST", "torrents/delete",
                          data={"hashes": hash_, "deleteFiles": "true" if borrar_datos else "false"})
