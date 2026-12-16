"""Normalización de títulos para búsqueda. Delegada en el catálogo para que
`GET /obras?q=` y `catalogo.alias.titulo_normalizado` usen la misma clave
(sin tildes, minúsculas, sin puntuación, romanos a números, sin artículo inicial).
"""
from sparrow.catalogo.normalizar import normalizar as _normalizar


def normalizar(texto: str) -> str:
    return _normalizar(texto)
