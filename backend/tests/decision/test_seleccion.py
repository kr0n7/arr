from sparrow.decision.seleccion import (
    InfoRelease, Objetivo, PerfilDecision, elegir, evaluar, info_desde,
)
from sparrow.indexadores.modelos import ReleaseIndexador

GB = 1024**3


def rel(titulo="x", tam=4 * GB, seeders=10, free=1.0, idx=1):
    return ReleaseIndexador(indexador_id=idx, titulo=titulo, enlace_descarga="u", tamano=tam,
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


# --- Prioridad de indexadores con margen (24 dic 2026) ---
# ids ficticios: 4 = PuntoTorrent (prioridad 1), 5 = UnionFansub (2), 3 = HD-Olimpo (25)
PRIORIDADES = {4: 1, 5: 2, 3: 25}


def test_prioritario_dentro_del_margen_gana():
    p = PerfilDecision()
    # HD-Olimpo puntúa un poco más (bluray frente a webdl: +2), dentro del margen de 10.
    hd = evaluar(rel("hd", idx=3), InfoRelease(resolucion=1080, fuente="bluray", idiomas=["es"]), 1, PELI, p)
    punto = evaluar(rel("punto", idx=4), InfoRelease(resolucion=1080, fuente="webdl", idiomas=["es"]), 1, PELI, p)
    assert hd.puntuacion > punto.puntuacion
    assert elegir([hd, punto], PRIORIDADES).release.titulo == "punto"
    # Y entre dos prioritarios dentro del margen manda el de menor número (1 antes que 2).
    fansub = evaluar(rel("fansub", idx=5), InfoRelease(resolucion=1080, fuente="webdl", idiomas=["es"]), 1, PELI, p)
    assert elegir([hd, fansub, punto], PRIORIDADES).release.titulo == "punto"
    assert elegir([hd, fansub], PRIORIDADES).release.titulo == "fansub"


def test_claramente_mejor_gana_pese_a_prioridad():
    p = PerfilDecision()
    # 1080p bluray en castellano frente a 720p hdtv sin castellano: diferencia >> margen.
    hd = evaluar(rel("hd", idx=3), InfoRelease(resolucion=1080, fuente="bluray", idiomas=["es"]), 1, PELI, p)
    punto = evaluar(rel("punto", idx=4), InfoRelease(resolucion=720, fuente="hdtv", idiomas=["en"]), 1, PELI, p)
    assert hd.puntuacion - punto.puntuacion > 10
    assert elegir([hd, punto], PRIORIDADES).release.titulo == "hd"


def test_sin_mapa_comportamiento_de_siempre():
    p = PerfilDecision()
    hd = evaluar(rel("hd", idx=3), InfoRelease(resolucion=1080, fuente="bluray", idiomas=["es"]), 1, PELI, p)
    punto = evaluar(rel("punto", idx=4), InfoRelease(resolucion=1080, fuente="webdl", idiomas=["es"]), 1, PELI, p)
    assert elegir([hd, punto]).release.titulo == "hd"
    assert elegir([hd, punto], None).release.titulo == "hd"
    assert elegir([hd, punto], {}).release.titulo == "hd"


def test_rechazado_no_gana_por_prioridad():
    p = PerfilDecision()
    # El prioritario está rechazado (fuente prohibida): no entra ni con margen.
    punto = evaluar(rel("punto", idx=4), InfoRelease(fuente="cam", idiomas=["es"]), 1, PELI, p)
    hd = evaluar(rel("hd", idx=3), InfoRelease(resolucion=1080, fuente="webdl", idiomas=["es"]), 1, PELI, p)
    assert elegir([punto, hd], PRIORIDADES).release.titulo == "hd"
    assert elegir([punto], PRIORIDADES) is None


def test_info_desde_tolerante():
    i = info_desde({"titulo": "X", "fuente": "WEB-DL", "resolucion": "1080p", "idiomas_audio": ["es"]})
    assert (i.fuente, i.resolucion, i.idiomas) == ("webdl", 1080, ["es"])
