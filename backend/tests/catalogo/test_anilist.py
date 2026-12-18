import httpx
import pytest

from sparrow.catalogo.anilist import ClienteAniList, coincidencia_clara, resolver
from sparrow.catalogo.modelos import TipoObra

asyncio = pytest.mark.asyncio

DBZ = {
    "id": 8133,
    "format": "TV",
    "countryOfOrigin": "JP",
    "startDate": {"year": 1989},
    "title": {"romaji": "Dragon Ball Z", "english": "Dragon Ball Z", "native": "ドラゴンボールZ"},
    "synonyms": ["DBZ"],
}


def test_coincidencia_clara_por_titulo_y_anio():
    assert coincidencia_clara(DBZ, ["Dragon Ball Z"], TipoObra.SERIE, 1989)
    assert coincidencia_clara(DBZ, ["ドラゴンボールZ", "Dragon Ball Z"], TipoObra.SERIE, None)


def test_coincidencia_rechaza_remake_por_anio():
    # Mismo nombre, otro año: no es coincidencia clara.
    assert not coincidencia_clara(DBZ, ["Dragon Ball Z"], TipoObra.SERIE, 2015)


def test_coincidencia_rechaza_formato_incompatible():
    assert not coincidencia_clara(DBZ, ["Dragon Ball Z"], TipoObra.PELICULA, 1989)
    assert not coincidencia_clara({**DBZ, "format": "MUSIC"}, ["Dragon Ball Z"], TipoObra.SERIE, 1989)


def test_coincidencia_rechaza_titulo_distinto():
    assert not coincidencia_clara(DBZ, ["Dragon Ball GT"], TipoObra.SERIE, 1989)


class FalsoAniList:
    def __init__(self, por_id=None, buscar=None):
        self._por_id, self._buscar = por_id, buscar or []

    async def por_id(self, anilist_id):
        return self._por_id

    async def buscar(self, titulo):
        return self._buscar


@asyncio
async def test_resolver_por_id_guardado():
    media = await resolver(FalsoAniList(por_id=DBZ), titulos=["Lo que sea"],
                           tipo=TipoObra.SERIE, anio=None, anilist_id=8133)
    assert media is DBZ


@asyncio
async def test_resolver_por_busqueda_y_sin_coincidencia():
    falso = FalsoAniList(buscar=[{**DBZ, "id": 999, "format": "MOVIE"}, DBZ])
    media = await resolver(falso, titulos=["Dragon Ball Z"], tipo=TipoObra.SERIE, anio=1989)
    assert media is DBZ
    assert await resolver(falso, titulos=["Otra cosa"], tipo=TipoObra.SERIE, anio=None) is None


@asyncio
async def test_cliente_respeta_429_y_reintenta():
    llamadas = []

    def manejador(request):
        llamadas.append(1)
        if len(llamadas) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"data": {"Media": DBZ}})

    cliente = ClienteAniList(cliente=httpx.AsyncClient(transport=httpx.MockTransport(manejador)),
                             por_segundo=1000)
    assert await cliente.por_id(8133) == DBZ
    assert len(llamadas) == 2
