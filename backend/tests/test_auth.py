from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from sparrow.models import Token
from tests.conftest import CSRF


async def test_setup_y_login(cliente):
    r = await cliente.get("/api/v1/auth/estado")
    assert r.json() == {"configurado": False}
    r = await cliente.get("/api/v1/sistema/salud")
    assert r.json()["bd"] is True
    r = await cliente.post("/api/v1/auth/setup", json={"usuario": "javi", "password": "secreto123"})
    assert r.status_code == 201
    assert r.json()["ambito"] == "admin"
    assert "sparrow_sesion" in r.cookies
    # segundo setup prohibido
    r = await cliente.post("/api/v1/auth/setup", json={"usuario": "otro", "password": "secreto123"})
    assert r.status_code == 409
    r = await cliente.get("/api/v1/auth/yo")
    assert r.json()["usuario"]["usuario"] == "javi"
    assert r.json()["via"] == "sesion"


async def test_login_incorrecto_y_limite(cliente, admin):
    cliente.cookies.clear()
    for _ in range(5):
        r = await cliente.post("/api/v1/auth/login", json={"usuario": "javi", "password": "mal"})
        assert r.status_code == 401
        assert r.json()["codigo"] == "credenciales"
    r = await cliente.post("/api/v1/auth/login", json={"usuario": "javi", "password": "secreto123"})
    assert r.status_code == 429
    assert r.json()["codigo"] == "demasiados_intentos"


async def test_sin_autenticar(cliente):
    r = await cliente.get("/api/v1/obras")
    assert r.status_code == 401
    assert r.json()["codigo"] == "no_autenticado"


async def test_csrf(admin):
    r = await admin.post("/api/v1/tokens", json={"nombre": "x"}, headers={"X-Requested-With": ""})
    assert r.status_code == 403
    assert r.json()["codigo"] == "csrf"


async def test_logout(admin):
    r = await admin.post("/api/v1/auth/logout")
    assert r.status_code == 204
    admin.cookies.clear()
    assert (await admin.get("/api/v1/auth/yo")).status_code == 401


async def test_cambiar_password(admin):
    r = await admin.post("/api/v1/auth/password", json={"actual": "mal", "nueva": "nueva12345"})
    assert r.status_code == 400
    r = await admin.post("/api/v1/auth/password", json={"actual": "secreto123", "nueva": "nueva12345"})
    assert r.status_code == 204
    admin.cookies.clear()
    r = await admin.post("/api/v1/auth/login", json={"usuario": "javi", "password": "nueva12345"})
    assert r.status_code == 200


async def test_tokens_ambito(admin, cliente):
    r = await admin.post("/api/v1/tokens", json={"nombre": "ha", "ambito": "lectura"})
    assert r.status_code == 201
    tok = r.json()["token"]
    assert tok.startswith("spw_")
    assert "secreto_hash" not in r.json()
    h = {"Authorization": f"Bearer {tok}"}
    sin = admin.cookies
    admin.cookies = {}
    assert (await admin.get("/api/v1/obras", headers=h)).status_code == 200
    r = await admin.post("/api/v1/peticiones", json={"tmdb_id": 1, "tipo": "pelicula"}, headers=h)
    assert r.status_code == 403
    # sin CSRF con Bearer: permitido (aquí falla por ámbito, no por CSRF)
    assert r.json()["codigo"] == "sin_permiso"
    r = await admin.get("/api/v1/auth/yo", headers=h)
    assert r.json()["via"] == "token" and r.json()["ambito"] == "lectura"
    admin.cookies = sin
    # listado sin secreto
    r = await admin.get("/api/v1/tokens")
    assert r.json()["total"] == 1 and "token" not in r.json()["items"][0]
    # revocar
    tid = r.json()["items"][0]["id"]
    assert (await admin.delete(f"/api/v1/tokens/{tid}")).status_code == 204
    admin.cookies = {}
    assert (await admin.get("/api/v1/obras", headers=h)).status_code == 401


async def test_token_invalido(cliente):
    r = await cliente.get("/api/v1/obras", headers={"Authorization": "Bearer eco_xx_yy"})
    assert r.status_code == 401
    r = await cliente.get("/api/v1/obras", headers={"Authorization": "Bearer basura"})
    assert r.status_code == 401


async def test_token_caducado(admin, sesion):
    futuro = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    r = await admin.post("/api/v1/tokens", json={"nombre": "t", "ambito": "admin", "caduca_en": futuro})
    assert r.status_code == 201
    tok, tid = r.json()["token"], r.json()["id"]
    await sesion.execute(update(Token).where(Token.id == tid).values(caduca=datetime.now(UTC) - timedelta(seconds=1)))
    await sesion.commit()
    admin.cookies = {}
    assert (await admin.get("/api/v1/obras", headers={"Authorization": f"Bearer {tok}"})).status_code == 401


async def test_token_caducidad_pasada(admin):
    pasado = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    r = await admin.post("/api/v1/tokens", json={"nombre": "t", "caduca_en": pasado})
    assert r.status_code == 422


async def test_usuario_no_crea_token_admin(usuario):
    r = await usuario.post("/api/v1/tokens", json={"nombre": "t", "ambito": "admin"})
    assert r.status_code == 403
    r = await usuario.post("/api/v1/tokens", json={"nombre": "t", "ambito": "peticiones"})
    assert r.status_code == 201


async def test_degradar_recorta_token(admin):
    r = await admin.post("/api/v1/usuarios", json={"usuario": "luis", "password": "secreto789", "rol": "admin"})
    uid = r.json()["id"]
    from tests.conftest import _cliente_logueado
    luis = await _cliente_logueado("luis", "secreto789")
    tok = (await luis.post("/api/v1/tokens", json={"nombre": "t", "ambito": "admin"})).json()["token"]
    await luis.aclose()
    assert (await admin.patch(f"/api/v1/usuarios/{uid}", json={"rol": "usuario"})).status_code == 200
    admin.cookies = {}
    r = await admin.get("/api/v1/auth/yo", headers={"Authorization": f"Bearer {tok}"})
    assert r.json()["ambito"] == "peticiones"


async def test_ultimo_admin(admin):
    yo = (await admin.get("/api/v1/auth/yo")).json()["usuario"]["id"]
    r = await admin.patch(f"/api/v1/usuarios/{yo}", json={"rol": "usuario"})
    assert r.status_code == 409 and r.json()["codigo"] == "ultimo_admin"
    assert (await admin.delete(f"/api/v1/usuarios/{yo}")).status_code == 409


async def test_usuario_sin_admin(usuario):
    assert (await usuario.get("/api/v1/usuarios")).status_code == 403
    assert (await usuario.get("/api/v1/sistema/ajustes")).status_code == 403
    assert (await usuario.get("/api/v1/obras")).status_code == 200


async def test_usuario_desactivado_pierde_sesion(admin, usuario):
    uid = (await usuario.get("/api/v1/auth/yo")).json()["usuario"]["id"]
    assert (await admin.patch(f"/api/v1/usuarios/{uid}", json={"activo": False})).status_code == 200
    assert (await usuario.get("/api/v1/auth/yo")).status_code == 401
    usuario.cookies.clear()
    r = await usuario.post("/api/v1/auth/login", json={"usuario": "ana", "password": "secreto456"}, headers=CSRF)
    assert r.status_code == 401


async def test_limite_por_usuario_aunque_cambie_la_ip(cliente, admin, sesion):
    from datetime import UTC, datetime

    from sparrow.models import IntentoLogin

    # 20 fallos desde IPs distintas: el tope por usuario bloquea aunque la IP actual esté limpia.
    sesion.add_all(
        IntentoLogin(usuario="javi", ip=f"10.0.0.{i}", ok=False, fecha=datetime.now(UTC)) for i in range(20)
    )
    await sesion.commit()
    cliente.cookies.clear()
    r = await cliente.post("/api/v1/auth/login", json={"usuario": "javi", "password": "secreto123"})
    assert r.status_code == 429


async def test_compatibilidad_nombre_anterior(admin, sesion):
    """Tokens eco_, cookie ecoarr_sesion y cabecera X-Requested-With: ecoarr siguen valiendo."""
    from sparrow.auth import seguridad as seg

    tok = (await admin.post("/api/v1/tokens", json={"nombre": "viejo", "ambito": "lectura"})).json()["token"]
    viejo = "eco_" + tok.split("_", 1)[1]
    assert seg.partir_token_api(viejo) is not None
    from sparrow.main import app
    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get("/api/v1/obras", headers={"Authorization": f"Bearer {viejo}"})).status_code == 200
        c.cookies.set("ecoarr_sesion", admin.cookies.get("sparrow_sesion"))
        assert (await c.get("/api/v1/auth/yo")).status_code == 200
        r = await c.post("/api/v1/tokens", json={"nombre": "x", "ambito": "lectura"}, headers={"X-Requested-With": "ecoarr"})
        assert r.status_code == 201


def test_variables_ecoarr_siguen_valiendo(monkeypatch):
    from sparrow import config

    monkeypatch.setenv("ECOARR_AUTOAPROBAR", "true")
    monkeypatch.delenv("SPARROW_AUTOAPROBAR", raising=False)
    config.compatibilidad_entorno()
    assert config.Ajustes().autoaprobar is True
    monkeypatch.setenv("SPARROW_AUTOAPROBAR", "false")
    config.compatibilidad_entorno()
    assert config.Ajustes().autoaprobar is False  # la nueva manda
