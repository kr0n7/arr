import pytest

from sparrow.catalogo.modelos import OrigenAlias, TipoObra
from sparrow.catalogo.servicio import analizar_consulta, variantes_consulta
from sparrow.catalogo.tmdb import ErrorTMDB, NoEncontrado

asyncio = pytest.mark.asyncio


@pytest.mark.parametrize("texto,limpio,anio", [
    ("Amelie 2001", "Amelie", 2001),
    ("Amelie (2001)", "Amelie", 2001),
    ("1917", "1917", None),
    ("Blade Runner 2049", "Blade Runner", 2049),  # ambiguo: se reintenta sin año si no hay resultados
    ("La casa de papel temporada 2", "La casa de papel", None),
    ("Los Serrano 3x05", "Los Serrano", None),
])
def test_analizar_consulta(texto, limpio, anio):
    assert analizar_consulta(texto) == (limpio, anio)


def test_variantes():
    assert variantes_consulta("El señor de los anillos") == [
        "El señor de los anillos", "El senor de los anillos", "senor de los anillos"]


@asyncio
async def test_ficha_pelicula_con_alias(catalogo):
    obra = await catalogo.pelicula(120)
    assert obra.tipo == TipoObra.PELICULA
    assert obra.titulo.startswith("El señor de los anillos")
    assert obra.anio == 2001 and obra.ids.imdb == "tt0120737"
    origenes = {a.origen for a in obra.alias}
    assert {OrigenAlias.ES, OrigenAlias.ORIGINAL, OrigenAlias.ALTERNATIVO, OrigenAlias.TRADUCCION} <= origenes
    titulos = [a.titulo for a in obra.alias]
    assert "ESDLA: La comunidad" in titulos
    assert "ロード・オブ・ザ・リング" not in titulos  # japonés fuera
    # El alias MX igual al es-ES no se duplica
    assert len({a.normalizado for a in obra.alias}) == len(obra.alias)


@asyncio
async def test_ficha_serie_sinopsis_de_respaldo_y_temporadas(catalogo):
    obra = await catalogo.serie(1000)
    assert obra.sinopsis == "Bumbling detective."  # es-ES vacía → inglés
    assert obra.ids.tvdb == 72497
    assert [t.numero for t in obra.temporadas] == [0, 1]
    assert obra.grupos_episodios[0].tipo == 2
    t = await catalogo.temporada(1000, 1)
    assert t.episodios[0].titulo == "Gadget y el ladrón"
    assert t.episodios[1].fecha_emision is None


@asyncio
async def test_buscar_sin_tildes_y_con_anio(catalogo):
    res = await catalogo.buscar("senor de los anillos 2001")
    assert res and res[0].tmdb_id == 120


@asyncio
async def test_buscar_anio_erroneo_reintenta_sin_anio(catalogo, falso):
    res = await catalogo.buscar("El señor de los anillos 1999")
    assert res and res[0].tmdb_id == 120


@asyncio
async def test_buscar_titulo_original(catalogo):
    res = await catalogo.buscar("The Lord of the Rings", tipo=TipoObra.PELICULA)
    assert res[0].tmdb_id == 120
    assert res[0].coincide_con.startswith("The Lord")


@asyncio
async def test_buscar_serie_con_temporada_en_texto(catalogo):
    res = await catalogo.buscar("inspector gadget temporada 1")
    assert res[0].tipo == TipoObra.SERIE and res[0].tmdb_id == 1000


@asyncio
async def test_buscar_marca_biblioteca_por_alias(catalogo):
    obra = await catalogo.pelicula(120)
    catalogo.repo.agregar(obra)
    # Alias que TMDB no encuentra por búsqueda, pero está en la biblioteca.
    res = await catalogo.buscar("ESDLA la comunidad")
    assert res[0].tmdb_id == 120 and res[0].en_biblioteca
    assert res[0].coincide_con == "ESDLA: La comunidad"


@asyncio
async def test_tendencias_ignora_personas(catalogo):
    res = await catalogo.tendencias()
    assert [(r.tipo, r.tmdb_id) for r in res.items] == [(TipoObra.PELICULA, 120), (TipoObra.SERIE, 1000)]


@asyncio
async def test_listado_cines_region_es(catalogo):
    res = await catalogo.listado("cines")
    assert res.items[0].tmdb_id == 120


@asyncio
async def test_resolver_tvdb(catalogo):
    r = await catalogo.resolver_externo(tvdb=72497)
    assert r.tmdb_id == 1000 and r.tipo == TipoObra.SERIE


@asyncio
async def test_episodios_por_grupo(catalogo):
    eps = await catalogo.episodios_por_grupo("grp1")
    # Caso «Los diarios de la boticaria»: TMDB S01E01-03, grupo «Seasons» separa S1/S2.
    assert [(e.temporada, e.numero, e.absoluto, e.tmdb_temporada, e.tmdb_numero) for e in eps] == [
        (0, 1, None, 0, 1), (1, 1, 1, 1, 1), (1, 2, 2, 1, 2), (2, 1, 3, 1, 3)]


@asyncio
async def test_cache_evita_repetir(catalogo, falso):
    await catalogo.pelicula(120)
    await catalogo.pelicula(120)
    assert sum(1 for r in falso.llamadas if r.url.path.endswith("/movie/120")) == 1


@asyncio
async def test_reintento_429(catalogo, falso):
    falso.fallos_429 = 2
    obra = await catalogo.serie(1000)
    assert obra.tmdb_id == 1000


@asyncio
async def test_429_persistente(catalogo, falso):
    falso.fallos_429 = 10
    with pytest.raises(ErrorTMDB):
        await catalogo.serie(1000)


@asyncio
async def test_404(catalogo):
    with pytest.raises(NoEncontrado):
        await catalogo.pelicula(999)


@asyncio
async def test_idioma_es_por_defecto(catalogo, falso):
    await catalogo.pelicula(120)
    assert falso.llamadas[-1].url.params["language"] == "es-ES"
