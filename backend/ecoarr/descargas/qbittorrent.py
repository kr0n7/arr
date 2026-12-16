"""Cliente de la Web API v2 de qBittorrent (4.1+), con la misma interfaz que Transmission.

Login con usuario y contraseña (cookie SID). Las descargas de Eco ARR llevan la etiqueta
(tag) `ecoarr`; lo demás no se toca. El hash del torrent se calcula aquí (infohash v1 del
.torrent o el btih del magnet) porque /torrents/add no lo devuelve.
"""
from __future__ import annotations

import base64
import hashlib
import re
from urllib.parse import parse_qs, urlparse

import httpx

from .transmission import ETIQUETA, ErrorTransmission, Torrent

# Estados de qBittorrent -> los mismos nombres que Transmission
ESTADOS = {
    "downloading": "descargando", "forcedDL": "descargando", "metaDL": "descargando", "stalledDL": "descargando",
    "queuedDL": "en_cola", "allocating": "en_cola", "checkingDL": "verificando", "checkingUP": "verificando",
    "checkingResumeData": "verificando", "moving": "verificando",
    "uploading": "sembrando", "forcedUP": "sembrando", "stalledUP": "sembrando", "queuedUP": "en_cola_seed",
    "pausedDL": "parado", "stoppedDL": "parado", "pausedUP": "parado", "stoppedUP": "parado",
    "error": "parado", "missingFiles": "parado",
}


class ErrorQBittorrent(ErrorTransmission):
    """Misma familia de error que Transmission: el resto del código captura uno solo."""


def _bdecode_fin(datos: bytes, i: int) -> int:
    """Índice donde acaba el valor bencode que empieza en `i`."""
    c = datos[i:i + 1]
    if c == b"i":
        return datos.index(b"e", i) + 1
    if c in (b"l", b"d"):
        i += 1
        while datos[i:i + 1] != b"e":
            i = _bdecode_fin(datos, i)
        return i + 1
    if c.isdigit():
        dos_puntos = datos.index(b":", i)
        return dos_puntos + 1 + int(datos[i:dos_puntos])
    raise ValueError("bencode no válido")


def infohash(torrent: bytes) -> str:
    """SHA-1 del diccionario `info` (infohash v1), en hex minúsculas."""
    if torrent[:1] != b"d":
        raise ValueError("no es un .torrent")
    i = 1
    while torrent[i:i + 1] != b"e":
        fin_clave = _bdecode_fin(torrent, i)
        clave = torrent[torrent.index(b":", i) + 1:fin_clave]
        fin_valor = _bdecode_fin(torrent, fin_clave)
        if clave == b"info":
            return hashlib.sha1(torrent[fin_clave:fin_valor]).hexdigest()
        i = fin_valor
    raise ValueError(".torrent sin diccionario info")


def hash_magnet(magnet: str) -> str:
    for xt in parse_qs(urlparse(magnet).query).get("xt", []):
        if xt.lower().startswith("urn:btih:"):
            h = xt[9:]
            if re.fullmatch(r"[0-9a-fA-F]{40}", h):
                return h.lower()
            if re.fullmatch(r"[A-Z2-7a-z]{32}", h):
                return base64.b32decode(h.upper()).hex()
    raise ValueError("magnet sin btih")


class QBittorrent:
    def __init__(self, url: str, usuario: str | None = None, password: str | None = None,
                 transporte: httpx.AsyncBaseTransport | None = None) -> None:
        self.base = url.rstrip("/")
        self.usuario, self.password = usuario, password
        self._http = httpx.AsyncClient(transport=transporte, timeout=30.0, headers={"Referer": self.base})
        self._sesion = False

    async def cerrar(self) -> None:
        await self._http.aclose()

    async def _login(self) -> None:
        if self.usuario is None:
            self._sesion = True  # «Bypass authentication» para la red local
            return
        r = await self._http.post(f"{self.base}/api/v2/auth/login",
                                  data={"username": self.usuario, "password": self.password or ""})
        if r.status_code == 403 or r.text.strip() != "Ok.":
            raise ErrorQBittorrent("Credenciales de qBittorrent rechazadas (o IP bloqueada por fallos)")
        self._sesion = True

    async def _pedir(self, metodo: str, ruta: str, **kw) -> httpx.Response:
        for intento in range(2):
            if not self._sesion:
                await self._login()
            r = await self._http.request(metodo, f"{self.base}/api/v2/{ruta}", **kw)
            if r.status_code == 403 and intento == 0:
                self._sesion = False  # cookie caducada: un relogin
                continue
            if r.status_code >= 400:
                raise ErrorQBittorrent(f"qBittorrent {ruta}: HTTP {r.status_code} {r.text[:200]}")
            return r
        raise ErrorQBittorrent("qBittorrent: sin sesión")

    async def version(self) -> str:
        app = (await self._pedir("GET", "app/version")).text.strip()
        api = (await self._pedir("GET", "app/webapiVersion")).text.strip()
        return f"{app} (api {api})"

    async def anadir(self, *, torrent: bytes | None = None, magnet: str | None = None,
                     carpeta: str | None = None, etiquetas: list[str] | None = None) -> tuple[str, bool]:
        """Devuelve (hash, ya_existia)."""
        if torrent:
            h = infohash(torrent)
        elif magnet:
            h = hash_magnet(magnet)
        else:
            raise ValueError("torrent o magnet")
        if await self.torrents([h]):
            return h, True
        datos = {"tags": ",".join(etiquetas or [ETIQUETA]), "paused": "false", "stopped": "false"}
        if carpeta:
            datos["savepath"] = carpeta
        if torrent:
            r = await self._pedir("POST", "torrents/add", data=datos,
                                  files={"torrents": ("ecoarr.torrent", torrent, "application/x-bittorrent")})
        else:
            r = await self._pedir("POST", "torrents/add", data={**datos, "urls": magnet})
        if r.text.strip() not in ("Ok.", ""):
            raise ErrorQBittorrent(f"torrents/add: {r.text[:200]}")
        return h, False

    async def torrents(self, hashes: list[str] | None = None) -> list[Torrent]:
        params = {"hashes": "|".join(h.lower() for h in hashes)} if hashes else {}
        res = []
        for t in (await self._pedir("GET", "torrents/info", params=params)).json():
            progreso = float(t.get("progress", 0.0))
            res.append(Torrent(
                id=0, hash=t["hash"].lower(), nombre=t.get("name", ""),
                estado=ESTADOS.get(t.get("state", ""), "desconocido"), progreso=progreso,
                ratio=max(0.0, float(t.get("ratio", 0.0))), segundos_seed=int(t.get("seeding_time", 0)),
                carpeta=t.get("save_path", "").rstrip("/"),
                etiquetas=[x.strip() for x in (t.get("tags") or "").split(",") if x.strip()],
                error="qBittorrent: " + t["state"] if t.get("state") in ("error", "missingFiles") else None,
                terminado=progreso >= 1.0,
            ))
        return res

    async def quitar(self, hash_: str, borrar_datos: bool) -> None:
        await self._pedir("POST", "torrents/delete",
                          data={"hashes": hash_.lower(), "deleteFiles": "true" if borrar_datos else "false"})
