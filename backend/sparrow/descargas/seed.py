"""Reglas de seed: no se quita un torrent hasta cumplirlas (anti hit-and-run)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReglaSeed:
    ratio_minimo: float | None = 1.0
    segundos_minimos: int | None = 4 * 86400  # HD-Olimpo pide 4 días
    # True: basta con una de las dos; False: hacen falta ambas
    basta_una: bool = True


def puede_quitarse(ratio: float, segundos_seed: int, regla: ReglaSeed, seed_minimo_tracker: int | None = None) -> bool:
    segundos = max(filter(None, [regla.segundos_minimos, seed_minimo_tracker]), default=None)
    cumple_ratio = regla.ratio_minimo is not None and ratio >= regla.ratio_minimo
    cumple_tiempo = segundos is not None and segundos_seed >= segundos
    if seed_minimo_tracker and segundos_seed < seed_minimo_tracker:
        return False  # el mínimo del tracker es obligatorio siempre
    if regla.basta_una:
        return cumple_ratio or cumple_tiempo
    ok_ratio = regla.ratio_minimo is None or cumple_ratio
    ok_tiempo = segundos is None or cumple_tiempo
    return ok_ratio and ok_tiempo
