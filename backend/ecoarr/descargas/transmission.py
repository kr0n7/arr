"""Cliente RPC de Transmission (paquete DSM).

Protocolo: POST JSON a /transmission/rpc; la primera respuesta es 409 con la
cabecera X-Transmission-Session-Id, que hay que reenviar. Auth básica opcional.
Las descargas de Eco ARR llevan la etiqueta `ecoarr`; lo `manual` no se toca.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field

import httpx

ETIQUETA = "ecoarr"
CAMPOS = [
    "id", "hashString", "name", "status", "percentDone", "uploadRatio",
    "secondsSeeding", "downloadDir", "labels", "error", "errorString",
    "doneDate", "addedDate", "totalSize", "files", "isFinished",
]
# status de Transmission: 0 parado, 1/2 verificando, 3/4 descarga, 5/6 seed
ESTADOS = {0: "parado", 1: "verificando", 2: "verificando", 3: "en_cola", 4: "descargando",
           5: "en_cola_seed", 6: "sembrando"}


class ErrorTransmission(Exception):
    pass


@dataclass
class Torrent:
    id: int
    hash: str
    nombre: str
    estado: str
    progreso: float
    ratio: float
    segundos_seed: int
    carpeta: str
    etiquetas: list[str] = field(default_factory=list)
    error: str | None = None
    terminado: bool = False  # 100 % descargado
    ficheros: list[dict] = field(default_factory=list)  # [{name, length}]

    @classmethod
    def desde_rpc(cls, t: dict) -> "Torrent":
        return cls(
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
            r = await self._http.post(self.url, json=cuerpo, headers=h)
            if r.status_code == 409:
                self._sid = r.headers.get("X-Transmission-Session-Id")
                continue
            if r.status_code == 401:
                raise ErrorTransmission("Credenciales de Transmission rechazadas")
            r.raise_for_status()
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
        return [Torrent.desde_rpc(t) for t in a.get("torrents", [])]

    async def quitar(self, hash_: str, borrar_datos: bool) -> None:
        await self._rpc("torrent-remove", {"ids": [hash_], "delete-local-data": borrar_datos})
