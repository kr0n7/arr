import httpx

from ecoarr import secretos
from ecoarr.indexadores import servicio


async def test_crud_y_probar_cliente(admin, usuario, monkeypatch):
    r = await admin.get("/api/v1/clientes-descarga/tipos")
    assert {t["tipo"] for t in r.json()} == {"transmission", "qbittorrent"}
    alta = {"nombre": "Transmission", "tipo": "transmission", "url": "http://servidor:9091/transmission/rpc",
            "usuario": "u", "secreto_ref": "transmission"}
    assert (await usuario.post("/api/v1/clientes-descarga", json=alta)).status_code == 403
    r = await admin.post("/api/v1/clientes-descarga", json=alta)
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["preferido"] and not c["secreto_presente"] and c["prioridad"] == 1
    assert (await admin.post("/api/v1/clientes-descarga", json=alta)).status_code == 409
    assert (await admin.post("/api/v1/clientes-descarga", json={**alta, "nombre": "X", "tipo": "deluge"})).status_code == 422
    r = await admin.post("/api/v1/clientes-descarga", json={
        "nombre": "qB", "tipo": "qbittorrent", "url": "http://servidor:8080", "prioridad": 0})
    qb = r.json()
    lista = (await admin.get("/api/v1/clientes-descarga")).json()
    assert [x["nombre"] for x in lista] == ["qB", "Transmission"] and lista[0]["preferido"]
    r = await admin.patch(f"/api/v1/clientes-descarga/{qb['id']}", json={"activo": False})
    assert r.json()["activo"] is False and not r.json()["preferido"]

    def rpc(req: httpx.Request):
        if req.headers.get("x-transmission-session-id") != "S":
            return httpx.Response(409, headers={"X-Transmission-Session-Id": "S"})
        assert req.headers["authorization"].startswith("Basic ")
        return httpx.Response(200, json={"result": "success", "arguments": {"version": "4.0.6", "rpc-version": 18}})

    monkeypatch.setattr(servicio, "TRANSPORTE", httpx.MockTransport(rpc))
    monkeypatch.setattr(secretos, "_cache", {"transmission": {"password": "pw"}})
    r = await admin.post(f"/api/v1/clientes-descarga/{c['id']}/probar")
    assert r.json() == {"ok": True, "version": "4.0.6 (rpc 18)", "error": None}
    assert (await admin.get(f"/api/v1/clientes-descarga/{c['id']}")).json()["secreto_presente"]
    monkeypatch.setattr(servicio, "TRANSPORTE", httpx.MockTransport(lambda req: httpx.Response(401)))
    r = await admin.post(f"/api/v1/clientes-descarga/{c['id']}/probar")
    assert r.json()["ok"] is False and "rechazadas" in r.json()["error"]
    assert (await admin.delete(f"/api/v1/clientes-descarga/{qb['id']}")).status_code == 204
    assert len((await admin.get("/api/v1/clientes-descarga")).json()) == 1
