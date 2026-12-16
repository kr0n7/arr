from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest

from sparrow.indexadores import web
from sparrow.indexadores.base import ErrorLogin
from sparrow.indexadores.http import ClienteIndexador
from sparrow.indexadores.huella import construir_huella
from sparrow.indexadores.modelos import ConfigIndexador, Consulta, Origen, PerfilHuella
from sparrow.indexadores.plantillas import UNIONFANSUB
from sparrow.indexadores.sesiones import SesionesEnMemoria
from sparrow.indexadores.web import MotorWeb, PuntoTorrent
from tests.indexadores.falsos import Grabadora, ReservarFalso, sin_espera

UA = "Prowlarr/2.0.0.0 (alpine 3.22.0)"
HTML_PT = (Path(__file__).parent / "fixtures" / "puntotorrent.html").read_text()


def pt(responder):
    cfg = ConfigIndexador(id=2, nombre="PuntoTorrent", tipo="puntotorrent",
                          url_base="https://xbt.puntotorrent.com/",
                          secretos={"usuario": "javi", "password": "pw"})
    g = Grabadora(responder)
    res = ReservarFalso()
    ses = SesionesEnMemoria()
    cli = ClienteIndexador(cfg, construir_huella(cfg, UA), res, ses,
                           transporte=g.transporte(), dormir=sin_espera)
    return PuntoTorrent(cfg, cli), g, res, ses


def responder_pt(req):
    if req.method == "POST":
        return httpx.Response(302, headers={"location": "index.php",
                                            "set-cookie": "uid=1; path=/"})
    if req.url.path == "/index.php" and req.url.params.get("page") == "torrents":
        if "uid=1" not in req.headers.get("cookie", ""):
            return httpx.Response(302, headers={"location": "index.php?page=login"})
        return httpx.Response(200, text=HTML_PT, headers={"content-type": "text/html"})
    return httpx.Response(200, text='<form name="jump1"></form>', headers={"content-type": "text/html"})


def test_texto_con_filtros_de_prowlarr():
    a, *_ = pt(responder_pt)
    assert a.texto_busqueda(Consulta(texto="Los Aurones", temporada=1, episodio=1)) == "Los Aurones  01  01 "


async def test_login_y_busqueda_identicos():
    a, g, res, ses = pt(responder_pt)
    out = await a.buscar(Consulta(texto="Los Aurones", categorias=["59", "148"]))
    login, *resto = g.peticiones
    assert login.method == "POST" and str(login.url) == "https://xbt.puntotorrent.com/index.php?page=login"
    assert dict(parse_qsl(login.content.decode())) == {"uid": "javi", "pwd": "pw"}
    assert login.headers["referer"] == "https://xbt.puntotorrent.com/"
    busq = [r for r in g.peticiones if r.url.params.get("page") == "torrents"][-1]
    assert parse_qsl(urlsplit(str(busq.url)).query, keep_blank_values=True) == [
        ("page", "torrents"), ("category", "59;148;"), ("active", "0"),
        ("search", "Los Aurones"), ("order", "3"), ("by", "2"),
    ]
    assert busq.headers["user-agent"] == UA and "referer" not in busq.headers
    assert ses.leer(2) == {"uid": "1"}
    assert [l.tipo for l in res.llamadas][0] == "login"
    assert len(out) == 2
    a1, a2 = out
    assert a1.titulo.startswith("Los Aurones T01 [1x01] 1080p")
    assert a1.categoria == "59" and a1.tamano == int(1.37 * 1024**3)
    assert a1.seeders == 7 and a1.leechers == 2 and a1.grabs == 15
    assert a1.factor_descarga == 0.0 and a2.factor_subida == 2.0
    assert a1.enlace_descarga == "https://xbt.puntotorrent.com/download.php?id=abc&f=Los.torrent"
    assert a1.enlace_detalles == "https://xbt.puntotorrent.com/index.php?page=torrent-details&id=abc&f=Los.torrent"
    assert a1.fecha.isoformat() == "2026-12-10T00:00:00+01:00"
    assert a2.tamano == int(4200.5 * 1024**2)


async def test_relogin_si_la_sesion_caduca():
    a, g, res, ses = pt(responder_pt)
    ses.guardar(2, {"uid": "viejo"})
    out = await a.buscar(Consulta(texto="x"))
    assert len(out) == 2
    assert [l.tipo for l in res.llamadas] == ["consulta", "login", "consulta"]


# ---- UnionFansub (perfil identificado, plantilla predefinida, formulario) ----

UF_LOGIN = '''<html><form action="member.php" method="post">
<input name="action" value="do_login"><input name="my_post_key" value="k123">
<input name="username"><input name="password"></form></html>'''
UF_BROWSE = '''<html><div id="statusbar">hola</div><table class="tlist">
<tr><td>cat</td><td>nombre</td><td>f</td><td>a</td><td>fecha</td><td>tam</td><td>g</td><td>s</td><td>l</td><td>x</td></tr>
<tr><td><a href="browse.php?cat=1">A</a></td><td><a href="details.php?id=9&hit=1">Ranma 1/2 2ª Temporada</a> <span>Fansub X</span></td>
<td>12</td><td>x</td><td>hace 3 horas</td><td>4,5 GB</td><td>30</td><td>5</td><td>1</td><td>x</td></tr>
</table></html>'''


def uf(responder, cookie_modo=False):
    pl = UNIONFANSUB.model_copy(deep=True)
    if cookie_modo:
        pl.login.modo = "cookie"
    cfg = ConfigIndexador(id=3, nombre="UF", tipo="manual", url_base="https://torrent.unionfansub.com/",
                          perfil=PerfilHuella.IDENTIFICADO,
                          ajustes={"plantilla": pl.model_dump()},
                          secretos={"usuario": "javi", "password": "pw", "cookie": "mybbuser=abc; sid=1"})
    g = Grabadora(responder)
    res = ReservarFalso()
    cli = ClienteIndexador(cfg, construir_huella(cfg, None), res, SesionesEnMemoria(),
                           transporte=g.transporte(), dormir=sin_espera)
    return MotorWeb(cfg, cli), g, res


def responder_uf(req):
    if req.url.host == "foro.unionfansub.com" and req.method == "GET":
        return httpx.Response(200, text=UF_LOGIN, headers={"content-type": "text/html"})
    if req.method == "POST":
        return httpx.Response(200, text="ok", headers={"set-cookie": "mybbuser=abc; path=/"})
    return httpx.Response(200, text=UF_BROWSE, headers={"content-type": "text/html"})


@pytest.fixture(autouse=True)
def limpiar_cache():
    web._CACHE.clear()


async def test_unionfansub_formulario_huella_y_cache():
    a, g, res = uf(responder_uf)
    assert a.admite_rss is False
    out = await a.buscar(Consulta(texto="Ranma", categorias=["1"], temporada=2, origen=Origen.PETICION))
    get_form, post, busq = g.peticiones
    assert str(post.url) == "https://foro.unionfansub.com/member.php"
    datos = dict(parse_qsl(post.content.decode()))
    assert datos["my_post_key"] == "k123" and datos["username"] == "javi" and datos["remember"] == "yes"
    assert busq.headers["user-agent"].startswith("Sparrow/")
    assert parse_qsl(urlsplit(str(busq.url)).query) == [
        ("c1", "1"), ("incldead", "1"), ("sort", "4"), ("type", "desc"), ("search", "Ranma"),
    ]
    r = out[0]
    assert r.titulo == "Ranma 1/2 2 Temporada [Fansub X]"  # igual que la definición
    assert r.enlace_descarga == "https://torrent.unionfansub.com/download.php?torrent=9&aviso=1"
    assert r.seeders == 5 and r.leechers == 1 and r.grabs == 30 and r.fecha is not None
    # la misma búsqueda otra vez sale de la caché: ninguna petición nueva
    await a.buscar(Consulta(texto="Ranma", categorias=["1"], temporada=2, origen=Origen.PETICION))
    assert len(g.peticiones) == 3


async def test_unionfansub_cookie_caducada():
    def resp(req):
        return httpx.Response(200, text="<html>login</html>", headers={"content-type": "text/html"})

    a, g, res = uf(resp, cookie_modo=True)
    with pytest.raises(ErrorLogin):
        await a.buscar(Consulta(texto="x"))
    assert g.peticiones[0].headers["cookie"] == "mybbuser=abc; sid=1"
    assert len(g.peticiones) == 1


async def test_descarga_identificado_lleva_referer_de_ficha():
    def resp(req):
        if "download.php" in req.url.path:
            return httpx.Response(200, content=b"d4:infoe")
        return responder_uf(req)

    a, g, res = uf(resp)
    r = (await a.buscar(Consulta(texto="Ranma")))[0]
    d = await a.descargar(r, Origen.PETICION)
    assert d.torrent and g.peticiones[-1].headers["referer"] == r.enlace_detalles
    assert res.llamadas[-1].tipo == "grab"


def test_perfil_usuario_exige_cabeceras():
    from sparrow.indexadores.huella import HuellaIncompleta

    cfg = ConfigIndexador(id=4, nombre="x", tipo="manual", url_base="https://x/", perfil=PerfilHuella.USUARIO)
    with pytest.raises(HuellaIncompleta):
        construir_huella(cfg, None)
    cfg.cabeceras = {"User-Agent": "Mozilla/5.0 X", "Accept-Language": "es-ES,es;q=0.9"}
    h = construir_huella(cfg, None)
    assert h.referer == "https://x/" and h.jitter_segundos > 0 and "Accept" in h.cabeceras


async def test_probar_unionfansub_son_tres_peticiones():
    a, g, res = uf(responder_uf)
    resumen = await a.probar()
    assert resumen.startswith("OK: 1 filas, 1 con tamaño y seeders")
    assert [l.tipo for l in res.llamadas] == ["login", "login", "prueba"]
    assert len(g.peticiones) == 3


def test_fecha_relativa_de_unionfansub():
    from datetime import datetime, timedelta, timezone

    from sparrow.indexadores.util import parse_hace, parse_tamano

    ahora = datetime(2026, 12, 15, 20, 0, tzinfo=timezone.utc)
    assert parse_hace("4h57m", ahora) == ahora - timedelta(hours=4, minutes=57)
    assert parse_hace("2d 3h", ahora) == ahora - timedelta(days=2, hours=3)
    assert parse_tamano("41,03 MB") == int(41.03 * 1024**2)


def test_tipo_unionfansub_usa_su_plantilla_sin_ajustes():
    from sparrow.indexadores.fabrica import crear_adaptador
    from sparrow.indexadores.web import UnionFansub

    cfg = ConfigIndexador(id=5, nombre="UnionFansub", tipo="unionfansub", url_base="https://torrent.unionfansub.com/",
                          perfil=PerfilHuella.IDENTIFICADO, secretos={"usuario": "javi", "password": "pw"})
    a = crear_adaptador(cfg, ReservarFalso(), SesionesEnMemoria(), None)
    assert isinstance(a, UnionFansub) and a.p.nombre == "Union Fansub" and a.admite_rss is False
