"""Cliente RPC de Transmission.

Protocolo: POST JSON a /transmission/rpc; la primera respuesta es 409 con la
cabecera X-Transmission-Session-Id, que hay que reenviar. Auth básica opcional.
Las descargas de EcoARR llevan la etiqueta `ecoarr`; lo demás no se toca.
"""
from __future__ import annotations

import base64

import httpx

from .cliente import ETIQUETA, ErrorCliente, Torrent

__all__ = ["ETIQUETA", "ErrorTransmission", "Torrent", "Transmission", "torrent_desde_rpc"]
CAMPOS = [
    "id", "hashString", "name", "status", "percentDone", "uploadRatio",
    "secondsSeeding", "downloadDir", "labels", "error", "errorString",
    "doneDate", "addedDate", "totalSize", "files", "isFinished",
]
# status de Transmission: 0 parado, 1/2 verificando, 3/4 descarga, 5/6 seed
ESTADOS = {0: "parado", 1: "verificando", 2: "verificando", 3: "en_cola", 4: "descargando",
           5: "en_cola_seed", 6: "sembrando"}


class ErrorTransmission(ErrorCliente):
    pass


def torrent_desde_rpc(t: dict) -> Torrent:
    return Torrent(
        id=t["id"],
        hash=t["hashString"].lower(),
        nombre=t.get("name", ""),
        estado=ESTADOS.get(t.get("status", 0), "desconocido"),
        progreso=float(t.get("percentDone", 0.0)),
        ratio=max(0.0, float(t.get("uploadRatio", 0.0))),
        segundos_seed=int(t.get("secondsSeeding", 0)),
        carpeta=t.get("downloadDir", ""),
        etiquetas=list(t.get("labels") or []),
        error=t.get("errorString") if t.get("error") else None,
        terminado=float(t.get("percentDone", 0.0)) >= 1.0,
        ficheros=[{"nombre": f["name"], "tamano": f.get("length", 0)} for f in t.get("files", [])],
    )


class Transmission:
    def __init__(self, url: str, usuario: str | None = None, password: str | None = None,
                 transporte: httpx.AsyncBaseTransport | None = None) -> None:
        self.url = url
        auth = httpx.BasicAuth(usuario, password or "") if usuario else None
        self._http = httpx.AsyncClient(auth=auth, transport=transporte, timeout=30.0)
        self._sid: str | None = None

    async def cerrar(self) -> None:
        await self._http.aclose()

    async def _rpc(self, metodo: str, argumentos: dict | None = None) -> dict:
        cuerpo = {"method": metodo, "arguments": argumentos or {}}
        for _ in range(2):
            h = {"X-Transmission-Session-Id": self._sid} if self._sid else {}
            try:
                r = await self._http.post(self.url, json=cuerpo, headers=h)
            except httpx.HTTPError as e:
                raise ErrorTransmission(f"sin conexión con {self.url}: {e}") from e
            if r.status_code == 409:
                self._sid = r.headers.get("X-Transmission-Session-Id")
                continue
            if r.status_code == 401:
                raise ErrorTransmission("Credenciales de Transmission rechazadas")
            if r.status_code >= 400:
                raise ErrorTransmission(f"HTTP {r.status_code}")
            datos = r.json()
            if datos.get("result") != "success":
                raise ErrorTransmission(datos.get("result", "error desconocido"))
            return datos.get("arguments", {})
        raise ErrorTransmission("No se obtuvo X-Transmission-Session-Id")

    async def version(self) -> str:
        a = await self._rpc("session-get", {"fields": ["version", "rpc-version"]})
        return f"{a.get('version')} (rpc {a.get('rpc-version')})"

    async def anadir(self, *, torrent: bytes | None = None, magnet: str | None = None,
                     carpeta: str | None = None, etiquetas: list[str] | None = None) -> tuple[str, bool]:
        """Devuelve (hash, ya_existia)."""
        args: dict = {"paused": False}
        if torrent:
            args["metainfo"] = base64.b64encode(torrent).decode()
        elif magnet:
            args["filename"] = magnet
        else:
            raise ValueError("torrent o magnet")
        if carpeta:
            args["download-dir"] = carpeta
        args["labels"] = etiquetas or [ETIQUETA]
        a = await self._rpc("torrent-add", args)
        if "torrent-added" in a:
            return a["torrent-added"]["hashString"].lower(), False
        if "torrent-duplicate" in a:
            return a["torrent-duplicate"]["hashString"].lower(), True
        raise ErrorTransmission("torrent-add sin resultado")

    async def torrents(self, hashes: list[str] | None = None) -> list[Torrent]:
        args: dict = {"fields": CAMPOS}
        if hashes:
            args["ids"] = hashes
        a = await self._rpc("torrent-get", args)
        return [torrent_desde_rpc(t) for t in a.get("torrents", [])]

    async def quitar(self, hash_: str, borrar_datos: bool) -> None:
        await self._rpc("torrent-remove", {"ids": [hash_], "delete-local-data": borrar_datos})
