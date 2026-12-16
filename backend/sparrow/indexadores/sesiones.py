"""Cookies de sesión de los indexadores con login web.

Se guardan en un fichero por indexador bajo $SPARROW_DATOS/sesiones (0600), no
en la BBDD: son credenciales. Prowlarr las guarda 30 días; aquí igual.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Protocol

CADUCIDAD_SEGUNDOS = 30 * 86400


class AlmacenSesiones(Protocol):
    def leer(self, indexador_id: int) -> dict[str, str]: ...
    def guardar(self, indexador_id: int, cookies: dict[str, str]) -> None: ...
    def borrar(self, indexador_id: int) -> None: ...


class SesionesEnMemoria:
    def __init__(self) -> None:
        self.datos: dict[int, dict[str, str]] = {}

    def leer(self, indexador_id):
        return dict(self.datos.get(indexador_id, {}))

    def guardar(self, indexador_id, cookies):
        self.datos[indexador_id] = dict(cookies)

    def borrar(self, indexador_id):
        self.datos.pop(indexador_id, None)


class SesionesEnFichero:
    def __init__(self, carpeta: str | Path | None = None) -> None:
        base = carpeta or Path(os.environ.get("SPARROW_DATOS") or os.environ.get("ECOARR_DATOS", "/data")) / "sesiones"
        self.carpeta = Path(base)

    def _ruta(self, indexador_id: int) -> Path:
        return self.carpeta / f"{int(indexador_id)}.json"

    def leer(self, indexador_id):
        ruta = self._ruta(indexador_id)
        try:
            datos = json.loads(ruta.read_text())
        except (FileNotFoundError, ValueError):
            return {}
        if time.time() - datos.get("guardado", 0) > CADUCIDAD_SEGUNDOS:
            return {}
        return dict(datos.get("cookies", {}))

    def guardar(self, indexador_id, cookies):
        self.carpeta.mkdir(parents=True, exist_ok=True, mode=0o700)
        ruta = self._ruta(indexador_id)
        tmp = ruta.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"guardado": time.time(), "cookies": cookies}, f)
        os.replace(tmp, ruta)

    def borrar(self, indexador_id):
        self._ruta(indexador_id).unlink(missing_ok=True)
