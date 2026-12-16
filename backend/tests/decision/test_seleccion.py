from sparrow.decision.seleccion import (
    InfoRelease, Objetivo, PerfilDecision, elegir, evaluar, info_desde,
)
from sparrow.indexadores.modelos import ReleaseIndexador

GB = 1024**3


def rel(titulo="x", tam=4 * GB, seeders=10, free=1.0):
    return ReleaseIndexador(indexador_id=1, titulo=titulo, enlace_descarga="u", tamano=tam,
                            seeders=seeders, factor_descarga=free)


PELI = Objetivo(tipo="pelicula", anio=2020, duracion_minutos=100)


def test_rechazos_basicos():
    p = PerfilDecision()
    assert evaluar(rel(), InfoRelease(fuente="cam"), 1, PELI, p).rechazo.startswith("fuente prohibida")
    assert evaluar(rel(), InfoRelease(fuente="brdisk"), 1, PELI, p).rechazo.startswith("fuente prohibida")
    assert evaluar(rel(seeders=0), InfoRelease(), 1, PELI, p).rechazo == "sin seeders"
    assert "no coincide" in evaluar(rel(), InfoRelease(), 0.7, PELI, p).rechazo
    assert "grande" in evaluar(rel(tam=12 * GB), InfoRelease(), 1, PELI, p).rechazo  # 123 MB/min
    assert evaluar(rel(tam=9 * GB), InfoRelease(), 1, PELI, p).aceptada  # 92 MB/min
    assert "año" in evaluar(rel(), InfoRelease(anio=2015), 1, PELI, p).rechazo


def test_calidades_y_idioma():
    p = PerfilDecision(calidades=["720p", "1080p"], idioma_requerido="es")
    assert "calidad" in evaluar(rel(), InfoRelease(resolucion=2160), 1, PELI, p).rechazo
    assert "castellano" in evaluar(rel(), InfoRelease(resolucion=1080, idiomas=["en"]), 1, PELI, p).rechazo
    # idioma desconocido: se admite (los trackers españoles lo omiten a menudo)
    assert evaluar(rel(), InfoRelease(resolucion=1080), 1, PELI, p).aceptada


def test_series_temporada_episodio_y_packs():
    p = PerfilDecision(max_mb_minuto=130)
    obj = Objetivo(tipo="serie", temporada=1, episodios=[2])
    assert evaluar(rel(), InfoRelease(temporadas=[1], episodios=[2]), 1, obj, p).aceptada
    assert evaluar(rel(), InfoRelease(temporadas=[2], episodios=[2]), 1, obj, p).rechazo == "otra temporada"
    assert evaluar(rel(), InfoRelease(temporadas=[1], es_pack=True), 1, obj, p).aceptada
    temporada = Objetivo(tipo="serie", temporada=1)
    assert "suelto" in evaluar(rel(), InfoRelease(temporadas=[1], episodios=[3]), 1, temporada, p).rechazo
    assert "serie" in evaluar(rel(), InfoRelease(temporadas=[1]), 1, PELI, p).rechazo


def test_elegir_prefiere_castellano_y_calidad():
    p = PerfilDecision()
    a = evaluar(rel("en"), InfoRelease(resolucion=1080, fuente="bluray", idiomas=["en"]), 1, PELI, p)
    b = evaluar(rel("es"), InfoRelease(resolucion=1080, fuente="webdl", idiomas=["es", "en"]), 1, PELI, p)
    c = evaluar(rel("cam"), InfoRelease(fuente="cam", idiomas=["es"]), 1, PELI, p)
    assert elegir([a, b, c]).release.titulo == "es"
    assert elegir([c]) is None


def test_info_desde_tolerante():
    i = info_desde({"titulo": "X", "fuente": "WEB-DL", "resolucion": "1080p", "idiomas_audio": ["es"]})
    assert (i.fuente, i.resolucion, i.idiomas) == ("webdl", 1080, ["es"])
