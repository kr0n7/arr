import pytest

from sparrow.catalogo.parser import FUENTES, parsear_release

CASOS = [
    ("The.Last.of.Us.S01E03.1080p.WEB-DL.DUAL.Castellano.DD5.1.x264-PuntoTorrent",
     dict(titulo="The Last of Us", temporadas=[1], episodios=[3], fuente="webdl", resolucion=1080,
          codec="h264", idiomas=["es"], dual=True, grupo="PuntoTorrent", canales="5.1")),
    ("La Casa De Papel - Temporada 1 [HDTV 720p][Cap.101][AC3 5.1 Castellano]",
     dict(titulo="La Casa De Papel", temporadas=[1], episodios=[1], fuente="hdtv", resolucion=720, idiomas=["es"])),
    ("Oppenheimer (2023) [BluRay 1080p][Castellano AC3 5.1 - Ingles DTS][Subs]",
     dict(titulo="Oppenheimer", anio=2023, fuente="bluray", resolucion=1080, idiomas=["es", "en"], subtitulos=["es"])),
    ("Blade Runner 2049 (2017) [BDRemux 2160p HDR10 DV][Castellano TrueHD Atmos 7.1 - Ingles][Sub Esp-Ing]",
     dict(titulo="Blade Runner 2049", anio=2017, fuente="bdremux", resolucion=2160, subtitulos=["es", "en"],
          idiomas=["es", "en"])),
    ("Origen (Inception) (2010) MicroHD 1080p Dual",
     dict(titulo="Origen", titulo_alternativo="Inception", anio=2010, fuente="microhd", idiomas=["es"], dual=True)),
    ("Los Serrano - Temporada 3 [DVDRip][Cap.301_305][Español Castellano]",
     dict(titulo="Los Serrano", temporadas=[3], episodios=[1, 2, 3, 4, 5], fuente="dvdrip", es_pack=False)),
    ("Cuentame Como Paso [HDTV][Cap.1910]", dict(titulo="Cuentame Como Paso", temporadas=[19], episodios=[10])),
    ("Ranma ½ - 012 [1080p]", dict(titulo="Ranma ½", episodio_absoluto=12, resolucion=1080)),
    ("[SubsPlease] Frieren - 05 (1080p) [ABC123].mkv", dict(titulo="Frieren", episodio_absoluto=5, grupo="SubsPlease")),
    ("1917.2019.1080p.BluRay.x264-SPARKS", dict(titulo="1917", anio=2019, fuente="bluray", grupo="SPARKS")),
    ("2001 Una Odisea Del Espacio (1968) [BDRemux 1080p]", dict(titulo="2001 Una Odisea Del Espacio", anio=1968)),
    ("El Inspector Gadget Temporada 1 Completa [DVDRip][Castellano]",
     dict(titulo="El Inspector Gadget", temporadas=[1], episodios=[], es_pack=True, completa=True)),
    ("Dune Parte Dos 2024 1080p WEB-DL Latino", dict(titulo="Dune Parte Dos", anio=2024, idiomas=["es-419"])),
    ("Shogun.2024.S01E01-E03.2160p.DSNP.WEB-DL.DDP5.1.Atmos.HDR.H.265-FLUX",
     dict(titulo="Shogun", anio=2024, episodios=[1, 2, 3], codec="h265", resolucion=2160, grupo="FLUX")),
    ("Succession 4x05 HDTV VOSE", dict(titulo="Succession", temporadas=[4], episodios=[5], vose=True,
                                       subtitulos=["es"], idiomas=[])),
    ("Cam (2018) 1080p NF WEB-DL Spanish", dict(titulo="Cam", fuente="webdl", idiomas=["es"])),
    ("Avatar 2009 Version Extendida BluRay 1080p Castellano AC3", dict(titulo="Avatar", edicion="extendida")),
    ("Mr.Robot.S02.1080p.BluRay.x264-ROVERS", dict(titulo="Mr Robot", temporadas=[2], es_pack=True)),
    ("Los Aurones T1 [DVDRip][Cap.105]", dict(titulo="Los Aurones", temporadas=[1], episodios=[5])),
    ("Juego De Tronos Temporadas 1 a 3 [BluRay 720p][Castellano]",
     dict(titulo="Juego De Tronos", temporadas=[1, 2, 3], es_pack=True)),
    ("Pelicula.Nueva.2025.HDTS.x264-XYZ", dict(titulo="Pelicula Nueva", fuente="ts")),
    ("Otra Peli (2025) [CAM][Castellano]", dict(titulo="Otra Peli", fuente="cam")),
    ("Peli Rara (2025) [BR-DISK 1080p]", dict(fuente="brdisk")),
    ("Serie.S01E01.REPACK.1080p.WEB.h264-GRP", dict(repack=True, fuente="webdl", codec="h264")),
    ("Toy Story 3 (2010) [BluRay 3D SBS 1080p]", dict(titulo="Toy Story 3", tres_d=True)),
    ("Amelie (2001) [DVDRip][Frances - Castellano][Subs Forzados]",
     dict(idiomas=["es", "fr"], subs_forzados=True)),
]


@pytest.mark.parametrize("nombre,esperado", CASOS, ids=[c[0][:40] for c in CASOS])
def test_parsear(nombre, esperado):
    r = parsear_release(nombre)
    for campo, valor in esperado.items():
        actual = getattr(r, campo)
        if campo == "idiomas":
            assert sorted(actual) == sorted(valor), (campo, actual)
        else:
            assert actual == valor, (campo, actual, r.model_dump(exclude_defaults=True))


def test_fuente_siempre_de_la_lista():
    for nombre, _ in CASOS:
        f = parsear_release(nombre).fuente
        assert f is None or f in FUENTES


def test_resolucion_es_int():
    assert isinstance(parsear_release("X 2020 2160p").resolucion, int)
    assert parsear_release("X 2020 DVDRip").resolucion is None


def test_subs_no_cuentan_como_audio():
    r = parsear_release("Peli (2020) [BluRay 1080p][Ingles][Sub Español]")
    assert r.idiomas == ["en"]
    assert r.subtitulos == ["es"]
    assert not r.tiene_castellano


def test_quita_webs_sin_romper_titulos():
    assert parsear_release("[www.DivxTotal.com] Peli (2020) [DVDRip]").titulo == "Peli"
    assert parsear_release("Peli (2020) [DVDRip] www.mejortorrent.com").titulo == "Peli"
    assert parsear_release("La.Comunidad.2000.DVDRip").titulo == "La Comunidad"
