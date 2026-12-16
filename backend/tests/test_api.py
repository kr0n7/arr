from sqlalchemy import select

from sparrow.models import Alias, Trabajo


async def _trabajos(sesion, tipo):
    return (await sesion.execute(select(Trabajo).where(Trabajo.tipo == tipo))).scalars().all()


async def test_obra_crear_encola_catalogo(admin, sesion):
    r = await admin.post("/api/v1/obras", json={"tmdb_id": 603, "tipo": "pelicula"})
    assert r.status_code == 201, r.text
    oid = r.json()["id"]
    assert (await admin.post("/api/v1/obras", json={"tmdb_id": 603, "tipo": "pelicula"})).status_code == 409
    t = await _trabajos(sesion, "catalogo.actualizar_obra")
    assert len(t) == 1 and t[0].payload == {"obra_id": oid}
    sesion.add(Alias(obra_id=oid, titulo="Matrix", titulo_normalizado="matrix", origen="tmdb_titulo"))
    await sesion.commit()
    r = await admin.get("/api/v1/obras", params={"q": "MÁTRIX"})
    assert r.json()["total"] == 1
    r = await admin.patch(f"/api/v1/obras/{oid}", json={"vigilada": False, "orden_episodios": "absoluto"})
    assert r.json()["vigilada"] is False
    assert (await admin.get(f"/api/v1/obras/{oid}/temporadas")).json() == []
    assert (await admin.delete(f"/api/v1/obras/{oid}")).status_code == 204
    assert (await admin.get(f"/api/v1/obras/{oid}")).status_code == 404


async def test_peticion_usuario_pendiente_y_aprobacion(admin, usuario, sesion):
    r = await usuario.post("/api/v1/peticiones", json={"tmdb_id": 1399, "tipo": "serie", "temporadas": [2, 1, 1]})
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["estado"] == "pendiente" and p["temporadas"] == [1, 2] and p["usuario"] == "ana"
    assert await _trabajos(sesion, "peticiones.procesar") == []
    r = await usuario.post("/api/v1/peticiones", json={"tmdb_id": 1399, "tipo": "serie"})
    assert r.status_code == 409
    assert (await usuario.post(f"/api/v1/peticiones/{p['id']}/aprobar")).status_code == 403
    r = await admin.post(f"/api/v1/peticiones/{p['id']}/aprobar")
    assert r.json()["estado"] == "aprobada"
    t = await _trabajos(sesion, "peticiones.procesar")
    assert len(t) == 1 and t[0].clave_unica == f"peticion:{p['id']}"
    ev = (await admin.get("/api/v1/sistema/eventos")).json()
    assert {e["tipo"] for e in ev["items"]} >= {"peticion.creada", "peticion.aprobada"}


async def test_peticion_admin_autoaprobada_y_visibilidad(admin, usuario):
    r = await admin.post("/api/v1/peticiones", json={"tmdb_id": 10, "tipo": "pelicula"})
    assert r.json()["estado"] == "aprobada"
    assert (await usuario.get("/api/v1/peticiones")).json()["total"] == 0
    assert (await usuario.get(f"/api/v1/peticiones/{r.json()['id']}")).status_code == 404
    assert (await admin.get("/api/v1/peticiones")).json()["total"] == 1


async def test_peticion_cancelar_y_rechazar(admin, usuario):
    p = (await usuario.post("/api/v1/peticiones", json={"tmdb_id": 11, "tipo": "pelicula"})).json()
    r = await admin.post(f"/api/v1/peticiones/{p['id']}/rechazar", json={"motivo": "no"})
    assert r.json()["estado"] == "rechazada" and r.json()["motivo"] == "no"
    p2 = (await usuario.post("/api/v1/peticiones", json={"tmdb_id": 11, "tipo": "pelicula"})).json()
    assert (await usuario.delete(f"/api/v1/peticiones/{p2['id']}")).status_code == 204


async def test_indexadores_presupuesto_defecto(admin):
    r = await admin.post(
        "/api/v1/indexadores",
        json={"nombre": "HD-Olimpo", "tipo": "hdolimpo", "url_base": "https://hd-olimpo.club/", "secreto_ref": "hdolimpo"},
    )
    assert r.status_code == 201, r.text
    i = r.json()
    assert i["secreto_presente"] is True
    assert [(p["max_consultas"], p["max_grabs"], p["intervalo_min_segundos"]) for p in i["presupuestos"]] == [(300, 10, 2)]
    r = await admin.post(
        "/api/v1/indexadores",
        json={"nombre": "Otro", "tipo": "manual", "url_base": "https://x.example/", "perfil_huella": "usuario"},
    )
    assert [(p["max_consultas"], p["max_grabs"]) for p in r.json()["presupuestos"]] == [(60, 5)]
    assert r.json()["secreto_presente"] is False
    u = (await admin.get(f"/api/v1/indexadores/{i['id']}/presupuestos")).json()
    assert u[0]["usado_consultas"] == 0 and u[0]["libre_desde"] is None
    r = await admin.put(
        f"/api/v1/indexadores/{i['id']}/presupuestos",
        json=[{"ventana_segundos": 3600, "max_consultas": 20}, {"ventana_segundos": 86400, "max_consultas": 300, "max_grabs": 10}],
    )
    assert len(r.json()) == 2
    r = await admin.post(f"/api/v1/indexadores/{i['id']}/probar")
    assert r.status_code == 202 and r.json()["tipo"] == "indexadores.probar"
    r = await admin.patch(f"/api/v1/indexadores/{i['id']}", json={"activo": False})
    assert r.json()["activo"] is False
    tipos = {t["tipo"]: t for t in (await admin.get("/api/v1/indexadores/tipos")).json()}
    assert set(tipos) == {"hdolimpo", "puntotorrent", "unionfansub", "manual"}
    assert tipos["hdolimpo"]["secreto_presente"] is True
    assert tipos["unionfansub"]["perfil_huella"] == "identificado" and tipos["unionfansub"]["presupuesto"]["max_consultas"] == 30
    assert (await admin.delete(f"/api/v1/indexadores/{i['id']}")).status_code == 204
    assert [x["nombre"] for x in (await admin.get("/api/v1/indexadores")).json()] == ["Otro"]


async def test_trabajos_y_ajustes(admin):
    r = await admin.get("/api/v1/trabajos/tipos")
    assert "sistema.limpieza" in r.json()["tipos"]
    r = await admin.post("/api/v1/trabajos", json={"tipo": "no.existe"})
    assert r.status_code == 422
    r = await admin.post("/api/v1/trabajos", json={"tipo": "sistema.limpieza"})
    assert r.status_code == 202
    tid = r.json()["id"]
    r = await admin.post(f"/api/v1/trabajos/{tid}/cancelar")
    assert r.json()["estado"] == "cancelado"
    assert (await admin.post(f"/api/v1/trabajos/{tid}/reintentar")).json()["estado"] == "pendiente"
    r = await admin.put("/api/v1/sistema/ajustes/indexadores.pausa_global", json={"valor": True})
    assert r.json()["valor"] is True
    r = await admin.put("/api/v1/sistema/ajustes/indexadores.pausa_global", json={"valor": False})
    assert r.json()["valor"] is False


async def test_openapi(cliente):
    r = await cliente.get("/api/openapi.json")
    rutas = r.json()["paths"]
    assert "/api/v1/peticiones" in rutas and "/api/v1/tokens" in rutas
    assert (await cliente.get("/api/docs")).status_code == 200
