"""Selección del barrido continuo de subtítulos (lógica pura, sin base de datos).

El trabajo periódico `subtitulos.barrido` resume cada fichero de la
biblioteca en un `EstadoFichero` y esta función decide cuáles se encolan en
la pasada. Mantenerla pura permite probarla sin tocar la BD ni los trabajos.
"""
from __future__ import annotations

from dataclasses import dataclass

LIMITE_POR_PASADA = 25


@dataclass(frozen=True)
class EstadoFichero:
    fichero_id: int
    sondeado: bool  # el sondeo (ffprobe) ya corrió y quedó guardado en el fichero
    necesita: bool  # según el sondeo guardado: sin audio ni subs internos en español
    tiene_sub_es: bool = False  # ya hay un subtítulo en español registrado (externo)
    activo: bool = False  # hay un trabajo subtitulos.buscar activo (clave subs:<id>)
    busquedas: int = 0  # trabajos subtitulos.buscar ya creados para este fichero
    agotado: bool = False  # la cadena de reintentos se agotó (evento subtitulos_agotado)


def _elegible(e: EstadoFichero) -> bool:
    return not (e.activo or e.agotado or e.tiene_sub_es)


def seleccionar(estados: list[EstadoFichero], limite: int = LIMITE_POR_PASADA) -> list[int]:
    """Ids a encolar en esta pasada, como mucho `limite`.

    Prioridad: primero los nunca sondeados (el propio trabajo de búsqueda
    sondea al empezar) y después los que según el sondeo necesitan subtítulos
    y nunca se buscaron. Se saltan los que ya tienen subtítulo en español, un
    trabajo activo (dedupe por la clave única subs:<id>) o la cadena agotada.
    Dentro de cada grupo, orden por id para un avance determinista.
    """
    nunca_sondeados = sorted(e.fichero_id for e in estados if _elegible(e) and not e.sondeado)
    necesitan_sin_buscar = sorted(
        e.fichero_id
        for e in estados
        if _elegible(e) and e.sondeado and e.necesita and e.busquedas == 0
    )
    return (nunca_sondeados + necesitan_sin_buscar)[:limite]
