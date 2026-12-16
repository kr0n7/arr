"""Numeración oficial (mapa de temporadas) frente a TMDB al buscar y decidir."""
from sparrow.catalogo.numeracion import MapaTemporadas
from sparrow.catalogo.parser import parsear_release
from sparrow.indexadores.numeracion_obra import Numeracion

# Boticaria real: TMDB 1 temporada de 60; oficiales 1:1-24, 2:25-48, 3:49-
MAPA = MapaTemporadas.desde_texto("1: 1-24\n2: 25-48\n3: 49-")
BOTICARIA = Numeracion.desde(MAPA, [(0, 1)] + [(1, n) for n in range(1, 61)])


def _tmdb(nombre, num=BOTICARIA):
    i = num.a_tmdb(parsear_release(nombre))
    return i.temporadas, i.episodios, i.es_pack


def test_oficial_desde_tmdb():
    assert BOTICARIA.oficial(1, 54) == (3, 6)
    assert BOTICARIA.oficial(1, 24) == (1, 24) and BOTICARIA.oficial(1, 25) == (2, 1)
    assert BOTICARIA.oficial(0, 1) == (0, 1)


def test_release_oficial_tmdb_y_absoluto_casan_con_el_mismo_episodio():
    assert _tmdb("Los diarios de la boticaria S03E06 [1080p][HDO]") == ([1], [54], False)
    assert _tmdb("Los diarios de la boticaria S01E54 1080p WEB-DL") == ([1], [54], False)
    assert _tmdb("[SubsPlease] Kusuriya no Hitorigoto - 54 (1080p)") == ([1], [54], False)
    assert _tmdb("[Erai-raws] Kusuriya no Hitorigoto 2nd Season - 06 [1080p]") == ([1], [30], False)


def test_pack_oficial_son_sus_episodios_tmdb():
    t, e, pack = _tmdb("Los diarios de la boticaria S03 1080p")
    assert t == [1] and e == list(range(49, 61)) and pack


def test_numeracion_imposible_se_rechaza_y_sin_mapa_no_se_toca():
    assert _tmdb("Los diarios de la boticaria S05E01 1080p")[0] == [-1]
    sin_mapa = Numeracion.desde(None, [(1, n) for n in range(1, 11)] + [(2, n) for n in range(1, 11)])
    assert _tmdb("Serie S02E05 1080p", sin_mapa) == ([2], [5], False)
    assert _tmdb("[SubsPlease] Serie - 15 (1080p)", sin_mapa) == ([2], [5], False)  # absoluto 15 = S02E05
    assert sin_mapa.oficial(2, 5) == (2, 5)
