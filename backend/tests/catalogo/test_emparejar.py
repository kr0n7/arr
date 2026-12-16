from sparrow.catalogo.emparejar import consultas_texto, emparejar, filtrar_releases
from sparrow.catalogo.modelos import Alias, Obra, OrigenAlias, TipoObra
from sparrow.catalogo.normalizar import normalizar, similitud
from sparrow.catalogo.parser import parsear_release


def _alias(t, origen, pais=None):
    return Alias(titulo=t, normalizado=normalizar(t), origen=origen, pais=pais)


ORIGEN = Obra(tmdb_id=27205, tipo=TipoObra.PELICULA, titulo="Origen", titulo_original="Inception", anio=2010,
              alias=[_alias("Origen", OrigenAlias.ES), _alias("Inception", OrigenAlias.ORIGINAL),
                     _alias("El origen", OrigenAlias.ALTERNATIVO, "MX")])
SENOR = Obra(tmdb_id=120, tipo=TipoObra.PELICULA, titulo="El señor de los anillos: La comunidad del anillo",
             titulo_original="The Lord of the Rings: The Fellowship of the Ring", anio=2001)
PAPEL = Obra(tmdb_id=71446, tipo=TipoObra.SERIE, titulo="La casa de papel", titulo_original="La casa de papel",
             anio=2017, alias=[_alias("Money Heist", OrigenAlias.ALTERNATIVO, "US"),
                               _alias("Haus des Geldes", OrigenAlias.ALTERNATIVO, "DE")])


def test_normalizar():
    assert normalizar("El Señor de los Anillos: La Comunidad") == "senor de los anillos la comunidad"
    assert normalizar("Rocky II") == "rocky 2"
    assert normalizar("S.W.A.T.") == normalizar("S W A T")
    assert normalizar("Fast & Furious") == "fast y furious"
    assert similitud("dune", "dune parte dos") < 0.85


def test_empareja_por_alias_original_y_latino():
    assert emparejar(parsear_release("Inception.2010.1080p.BluRay.x264-GRP"), ORIGEN).coincide
    assert emparejar(parsear_release("El Origen (2010) [MicroHD 1080p][Latino]"), ORIGEN).coincide
    assert emparejar(parsear_release("Origen (Inception) (2010) [BDRemux]"), ORIGEN).coincide


def test_empareja_sin_tildes_ni_puntuacion():
    r = parsear_release("El.Senor.De.Los.Anillos.La.Comunidad.Del.Anillo.2001.EXTENDED.1080p.BluRay")
    assert emparejar(r, SENOR).coincide


def test_anio_tolerancia_y_rechazo():
    assert emparejar(parsear_release("Origen (2011) [BluRay 1080p]"), ORIGEN).coincide
    e = emparejar(parsear_release("Origen (1995) [DVDRip]"), ORIGEN)
    assert not e.coincide and e.motivo == "anio"


def test_serie_no_empareja_con_pelicula():
    e = emparejar(parsear_release("Origen S01E01 720p"), ORIGEN)
    assert not e.coincide and e.motivo == "es_serie"


def test_titulo_distinto_no_empareja():
    assert not emparejar(parsear_release("Originals (2010) 1080p"), ORIGEN).coincide


def test_consultas_texto_orden_y_limite():
    assert consultas_texto(SENOR) == [
        "El senor de los anillos La comunidad del anillo",
        "The Lord of the Rings The Fellowship of the Ring"]
    # Título y original iguales: no repite; alias alemán fuera.
    assert consultas_texto(PAPEL, max_variantes=5) == ["La casa de papel", "Money Heist"]
    assert consultas_texto(PAPEL, 2, 5, max_variantes=1, sufijo="sxxexx") == ["La casa de papel S02E05"]
    assert consultas_texto(PAPEL, 2, 5, max_variantes=1, sufijo="cap") == ["La casa de papel Cap.205"]


def test_filtrar_por_episodio_y_pack():
    nombres = [
        "La Casa De Papel - Temporada 2 [HDTV 720p][Cap.205][Castellano]",
        "La Casa De Papel - Temporada 2 [HDTV 720p][Cap.206][Castellano]",
        "La Casa De Papel Temporada 2 Completa [1080p]",
        "Money.Heist.S02E05.1080p.NF.WEB-DL",
        "La Casa De Papel - Temporada 1 [Cap.105]",
        "Casa de Papel Corea S01E05",
    ]
    res = filtrar_releases([parsear_release(n) for n in nombres], PAPEL, temporada=2, episodio=5)
    assert sorted(r.nombre for r, _ in res) == sorted([nombres[0], nombres[2], nombres[3]])
