"""Fuentes de subtítulos (estado y ajustes) y avisos a Home Assistant."""
from sparrow import avisos
from sparrow.subtitulos.buscador import PROVEEDORES


async def test_subtitulos_estado(admin):
    r = await admin.get("/api/v1/sistema/subtitulos")
    assert r.status_code == 200, r.text
    datos = {p["id"]: p for p in r.json()}
    assert set(datos) == set(PROVEEDORES)
    # Por defecto activas salvo Podnapisi, fuera de servicio (dominio caído).
    assert all(p["activo"] for pid, p in datos.items() if pid != "podnapisi")
    assert datos["podnapisi"]["activo"] is False
    assert datos["podnapisi"]["fuera_de_servicio"] is True
    assert datos["opensubtitlescom"]["fuera_de_servicio"] is False
    os_ = datos["opensubtitlescom"]
    assert os_["requiere_cuenta"] is True and os_["credenciales_configuradas"] is False
    assert os_["limite_diario"] == 20
    assert datos["subtitulamos"]["requiere_cuenta"] is False
    assert datos["subtitulamos"]["credenciales_configuradas"] is None


async def test_subtitulos_requiere_admin(usuario):
    r = await usuario.get("/api/v1/sistema/subtitulos")
    assert r.status_code == 403


async def test_ajuste_proveedores_validacion(admin):
    r = await admin.put("/api/v1/sistema/ajustes/subtitulos.proveedores", json={"valor": ["noexiste"]})
    assert r.status_code == 422
    r = await admin.put("/api/v1/sistema/ajustes/subtitulos.proveedores", json={"valor": "opensubtitlescom"})
    assert r.status_code == 422
    r = await admin.put("/api/v1/sistema/ajustes/subtitulos.proveedores",
                        json={"valor": ["podnapisi", "podnapisi", "gestdown"]})
    assert r.status_code == 200 and r.json()["valor"] == ["podnapisi", "gestdown"]
    datos = {p["id"]: p for p in (await admin.get("/api/v1/sistema/subtitulos")).json()}
    assert datos["podnapisi"]["activo"] is True and datos["opensubtitlescom"]["activo"] is False


async def test_ajustes_avisos_validacion(admin):
    r = await admin.put("/api/v1/sistema/ajustes/avisos.ha_url", json={"valor": "ftp://casa"})
    assert r.status_code == 422
    r = await admin.put("/api/v1/sistema/ajustes/avisos.ha_url", json={"valor": "http://192.168.1.100:8123/"})
    assert r.status_code == 200 and r.json()["valor"] == "http://192.168.1.100:8123"
    r = await admin.put("/api/v1/sistema/ajustes/avisos.ha_activo", json={"valor": "si"})
    assert r.status_code == 422
    r = await admin.put("/api/v1/sistema/ajustes/avisos.ha_activo", json={"valor": False})
    assert r.status_code == 200 and r.json()["valor"] is False


async def test_aviso_probar_desactivado(admin):
    await admin.put("/api/v1/sistema/ajustes/avisos.ha_activo", json={"valor": False})
    r = await admin.post("/api/v1/sistema/avisos/probar")
    assert r.status_code == 200 and r.json()["ok"] is False
    assert "desactivados" in r.json()["detalle"]


async def test_aviso_probar_sin_token(admin):
    # En el entorno de test no hay fichero de token montado: ok=False, sin error 500.
    r = await admin.post("/api/v1/sistema/avisos/probar")
    assert r.status_code == 200 and r.json()["ok"] is False
    assert "token" in r.json()["detalle"]


class _Resp:
    def __init__(self, codigo):
        self.status_code = codigo


class _ClienteFalso:
    codigo = 200
    ultima = None

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, headers=None, json=None):
        type(self).ultima = (url, headers, json)
        return _Resp(type(self).codigo)


async def test_enviar_aceptado_y_rechazado(monkeypatch):
    monkeypatch.setattr(avisos, "_token", lambda: "token-de-prueba")
    monkeypatch.setattr(avisos.httpx, "AsyncClient", _ClienteFalso)
    _ClienteFalso.codigo = 201
    ok, _ = await avisos.enviar("http://ha.local:8123/", "Título", "Mensaje")
    assert ok is True
    url, headers, cuerpo = _ClienteFalso.ultima
    assert url == "http://ha.local:8123/api/services/notify/mobile_app_iphone_de_javier"
    assert headers["Authorization"] == "Bearer token-de-prueba"
    assert cuerpo == {"title": "Título", "message": "Mensaje"}
    _ClienteFalso.codigo = 500
    ok, detalle = await avisos.enviar("http://ha.local:8123", "Título", "Mensaje")
    assert ok is False and "500" in detalle


async def test_enviar_sin_token_ni_red(monkeypatch):
    monkeypatch.setattr(avisos, "_token", lambda: None)
    ok, detalle = await avisos.enviar("http://127.0.0.1:9", "T", "M")
    assert ok is False and "token" in detalle
