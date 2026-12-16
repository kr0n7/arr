import pytest

from sparrow.catalogo.modelos import Episodio, GrupoEpisodios, Temporada
from sparrow.catalogo.numeracion import (
    MapaTemporadas,
    elegir_grupo_tracker,
    episodios_tmdb_de_release,
    indice_absolutos,
    absolutos_secuenciales,
    numero_en_tracker,
)
from sparrow.catalogo.parser import parsear_release

# TMDB: una temporada de 24 + especiales. Tracker: S01 (1-12) y S02 (13-24).
TEMPS = [
    Temporada(numero=0, episodios=[Episodio(temporada=0, numero=1)]),
    Temporada(numero=1, episodios=[Episodio(temporada=1, numero=n) for n in range(1, 25)]),
]
MAPA = MapaTemporadas.desde_texto("1: 1-12\n2: 13-24")
INDICE = indice_absolutos(TEMPS)
ABS = absolutos_secuenciales(TEMPS)


def test_texto_ida_y_vuelta():
    assert MapaTemporadas.desde_texto(MAPA.a_texto()) == MAPA
    m = MapaTemporadas.desde_texto("1: 1-12\n2: 13- @13")
    assert m.a_absoluto(2, 13) == 13 and m.desde_absoluto(30) == (2, 30)


@pytest.mark.parametrize("texto", ["1: 1-12\n2: 10-24", "1: 12-1", "1: 1-\n2: 13-24", "uno: 1-2"])
def test_texto_invalido(texto):
    with pytest.raises(ValueError):
        MapaTemporadas.desde_texto(texto)


def test_release_tracker_s02e05_es_tmdb_s01e17():
    info = parsear_release("Frieren S02E05 1080p WEB-DL VOSE")
    assert episodios_tmdb_de_release(info, INDICE, MAPA) == [(1, 17)]


def test_pack_temporada_tracker():
    info = parsear_release("Frieren Temporada 2 Completa [1080p][VOSE]")
    eps = episodios_tmdb_de_release(info, INDICE, MAPA)
    assert eps == [(1, n) for n in range(13, 25)]


def test_absoluto_no_necesita_mapa():
    info = parsear_release("[Grupo] Frieren - 17 [1080p]")
    assert episodios_tmdb_de_release(info, INDICE) == [(1, 17)]


def test_sin_mapa_numera_como_tmdb():
    assert episodios_tmdb_de_release(parsear_release("Frieren S01E17"), INDICE) == [(1, 17)]
    assert episodios_tmdb_de_release(parsear_release("Frieren S02E05"), INDICE) == []


def test_inverso_para_consultas():
    assert numero_en_tracker(1, 17, ABS, MAPA) == (2, 5)
    assert numero_en_tracker(1, 17, ABS, None) == (1, 17)


def test_desde_grupo_boticaria():
    """Datos reales (themoviedb.org, 15-12-2026): TMDB 1 temporada de 60;
    grupo «Seasons»: Specials, Season 1 (24), Season 2 (24), Season 3 (12)."""
    temps = [Temporada(numero=1, episodios=[Episodio(temporada=1, numero=n) for n in range(1, 61)])]
    abs_tmdb = absolutos_secuenciales(temps)
    grupo = [Episodio(temporada=0, numero=1, tmdb_temporada=0, tmdb_numero=1)]
    for temporada, (a, b) in {1: (1, 24), 2: (25, 48), 3: (49, 60)}.items():
        grupo += [Episodio(temporada=temporada, numero=i + 1, tmdb_temporada=1, tmdb_numero=n)
                  for i, n in enumerate(range(a, b + 1))]
    mapa = MapaTemporadas.desde_grupo(grupo, "seasons", abs_tmdb)
    assert mapa.a_texto() == "1: 1-24\n2: 25-48\n3: 49-60"
    indice = indice_absolutos(temps)
    # El tracker publica «Temporada 2 Cap.205» → TMDB S01E29
    info = parsear_release("Los Diarios De La Boticaria - Temporada 2 [WEB-DL 1080p][Cap.205][VOSE]")
    assert episodios_tmdb_de_release(info, indice, mapa) == [(1, 29)]
    info = parsear_release("Kusuriya no Hitorigoto S03E12 1080p")
    assert episodios_tmdb_de_release(info, indice, mapa) == [(1, 60)]
    assert numero_en_tracker(1, 49, abs_tmdb, mapa) == (3, 1)


def test_elegir_grupo():
    grupos = [GrupoEpisodios(id="a", nombre="Absolute", tipo=2),
              GrupoEpisodios(id="cours", nombre="Cours", tipo=7, num_episodios=48),
              GrupoEpisodios(id="seasons", nombre="Seasons", tipo=6, num_episodios=110),
              GrupoEpisodios(id="c", nombre="Story arcs", tipo=5)]
    assert elegir_grupo_tracker(grupos).id == "seasons"
    assert elegir_grupo_tracker([g for g in grupos if g.id != "seasons"]) is None


def test_desde_tvdb_boticaria():
    tvdb = [Episodio(temporada=0, numero=1)]
    for temporada, n in {1: 24, 2: 24, 3: 12}.items():
        tvdb += [Episodio(temporada=temporada, numero=i) for i in range(1, n + 1)]
    mapa = MapaTemporadas.desde_tvdb(tvdb, total_tmdb=60)
    assert mapa.a_texto() == "1: 1-24\n2: 25-48\n3: 49-60" and mapa.revisar is None
    assert not mapa.es_trivial({0: 62, 1: 60})
    assert MapaTemporadas.desde_tvdb(tvdb, total_tmdb=58).revisar


def test_mapa_trivial():
    tvdb = [Episodio(temporada=t, numero=i) for t in (1, 2) for i in range(1, 11)]
    assert MapaTemporadas.desde_tvdb(tvdb).es_trivial({1: 10, 2: 10})
