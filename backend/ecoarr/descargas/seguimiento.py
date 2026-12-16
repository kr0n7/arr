"""Máquina de estados de una descarga (descargas.descarga.estado).

encolada -> descargando -> [importar] -> importada (sigue sembrando)
         -> [reglas de seed cumplidas] -> eliminada
Cualquier estado activo -> fallida si el torrent desaparece o da error.
Una descarga ajena (propia=False: torrent que ya existía) nunca pasa a «quitar».
`siguiente_paso` es pura: decide; el trabajo periódico ejecuta.
"""
from __future__ import annotations

from dataclasses import dataclass

from .seed import ReglaSeed, puede_quitarse
from .transmission import ETIQUETA, Torrent

ACTIVOS = {"encolada", "descargando", "sembrando", "importada"}


@dataclass
class Paso:
    estado: str
    accion: str | None = None  # 'importar' | 'quitar' | None
    motivo: str | None = None
    progreso: float | None = None


def siguiente_paso(
    estado: str,
    torrent: Torrent | None,
    regla: ReglaSeed,
    seed_minimo_tracker: int | None = None,
    quitar_tras_seed: bool = True,
    propia: bool = True,
) -> Paso:
    if estado not in ACTIVOS:
        return Paso(estado)
    if torrent is None:
        if estado == "importada":
            return Paso("eliminada", motivo="quitado de Transmission fuera de Eco ARR")
        return Paso("fallida", motivo="el torrent ya no está en Transmission")
    if torrent.error and not torrent.terminado:
        return Paso("fallida", motivo=f"Transmission: {torrent.error}", progreso=torrent.progreso)
    if not torrent.terminado:
        return Paso("descargando", progreso=torrent.progreso)
    if estado in ("encolada", "descargando"):
        return Paso("sembrando", accion="importar", progreso=1.0)
    if estado == "sembrando":
        # importación pendiente o fallida antes: se reintenta en cada vuelta
        return Paso("sembrando", accion="importar", progreso=1.0)
    # importada
    if (
        quitar_tras_seed
        and propia
        and ETIQUETA in torrent.etiquetas
        and puede_quitarse(torrent.ratio, torrent.segundos_seed, regla, seed_minimo_tracker)
    ):
        return Paso("eliminada", accion="quitar", motivo="seed cumplido")
    return Paso("importada", progreso=1.0)
