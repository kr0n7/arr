from sparrow.catalogo.modelos import TipoObra
from sparrow.catalogo.servicio import LISTADOS, es_anime, obra_desde_tmdb


def test_es_anime_desde_listado_y_desde_detalle():
    # Listados y búsqueda: genre_ids. Ficha completa: genres detallados.
    assert es_anime({"genre_ids": [16, 10765], "original_language": "ja"})
    assert es_anime({"genres": [{"id": 16, "name": "Animación"}], "original_language": "ja"})
    assert not es_anime({"genres": [{"id": 16}], "original_language": "en"})
    assert not es_anime({"genres": [{"id": 18}], "original_language": "ja"})
    assert not es_anime({"original_language": "ja"})


DETALLE_DBZ = {
    "id": 12971, "name": "Dragon Ball Z", "original_name": "ドラゴンボールZ",
    "original_language": "ja", "first_air_date": "1989-04-26",
    "overview": "Goku y los guerreros Z.", "poster_path": None, "backdrop_path": None,
    "popularity": 100.0, "vote_average": 8.4,
    "genres": [{"id": 16, "name": "Animación"}, {"id": 10765, "name": "Sci-Fi & Fantasy"}],
    "status": "Ended", "external_ids": {"tvdb_id": 81472},
    "alternative_titles": {"results": []}, "translations": {"translations": []},
    "episode_run_time": [24], "seasons": [], "episode_groups": {"results": []},
}


def test_ficha_completa_recalcula_anime_desde_generos():
    obra = obra_desde_tmdb(DETALLE_DBZ, TipoObra.SERIE)
    assert obra.anime is True
    sin_animacion = {**DETALLE_DBZ, "genres": [{"id": 18, "name": "Drama"}]}
    assert obra_desde_tmdb(sin_animacion, TipoObra.SERIE).anime is False


def test_listados_de_series_son_discover_con_region_es():
    for clave in ("series_en_emision", "series_hoy", "series_populares"):
        ruta, tipo, extra = LISTADOS[clave]
        params = extra() if callable(extra) else extra
        assert ruta == "/discover/tv" and tipo is TipoObra.SERIE
        assert params["watch_region"] == "ES"
    en_emision = LISTADOS["series_en_emision"][2]()
    assert en_emision["air_date.gte"] <= en_emision["air_date.lte"]
