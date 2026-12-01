"""Pruebas del CRUD de usuarios (/api/users)."""
import uuid


def _datos() -> dict:
    sufijo = uuid.uuid4().hex[:8]
    return {"nombre": f"CRUD {sufijo}", "email": f"crud_{sufijo}@test.local", "password": "Secreta1"}


def test_crear_usuario(api):
    datos = _datos()
    r = api.post("/api/users", json=datos)
    assert r.status_code == 201
    assert r.json()["email"] == datos["email"]
    assert isinstance(r.json()["id"], int)


def test_listar_usuarios_incluye_el_creado(api):
    creado = api.post("/api/users", json=_datos()).json()
    r = api.get("/api/users")
    assert r.status_code == 200
    assert any(u["id"] == creado["id"] for u in r.json())


def test_obtener_usuario_por_id(api):
    creado = api.post("/api/users", json=_datos()).json()
    r = api.get(f"/api/users/{creado['id']}")
    assert r.status_code == 200
    assert r.json()["nombre"] == creado["nombre"]


def test_actualizar_usuario_y_su_contrasena(api, anon_api):
    datos = _datos()
    creado = api.post("/api/users", json=datos).json()
    r = api.put(f"/api/users/{creado['id']}", json={"nombre": "Nombre Editado", "password": "NuevaClave9"})
    assert r.status_code == 200
    assert r.json()["nombre"] == "Nombre Editado"
    # La contraseña nueva funciona y la anterior ya no.
    login = {"email": datos["email"], "password": "NuevaClave9"}
    assert anon_api.post("/api/auth/login", json=login).status_code == 200
    login["password"] = datos["password"]
    assert anon_api.post("/api/auth/login", json=login).status_code == 401


def test_actualizar_con_correo_de_otro_usuario_devuelve_409(api):
    a = api.post("/api/users", json=_datos()).json()
    b = api.post("/api/users", json=_datos()).json()
    assert api.put(f"/api/users/{b['id']}", json={"email": a["email"]}).status_code == 409


def test_eliminar_usuario(api):
    creado = api.post("/api/users", json=_datos()).json()
    assert api.delete(f"/api/users/{creado['id']}").status_code == 204
    assert api.get(f"/api/users/{creado['id']}").status_code == 404


def test_no_se_puede_eliminar_el_propio_usuario(api):
    yo = api.get("/api/auth/me").json()
    assert api.delete(f"/api/users/{yo['id']}").status_code == 400


def test_usuario_inexistente_devuelve_404(api):
    assert api.get("/api/users/99999999").status_code == 404
