"""Pruebas de registro, inicio de sesión y protección de endpoints."""
import uuid


def _nuevo_usuario() -> dict:
    sufijo = uuid.uuid4().hex[:8]
    return {"nombre": f"Registro {sufijo}", "email": f"reg_{sufijo}@test.local", "password": "Secreta1"}


def test_registro_crea_usuario(anon_api):
    datos = _nuevo_usuario()
    r = anon_api.post("/api/auth/register", json=datos)
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == datos["email"]
    assert body["nombre"] == datos["nombre"]
    assert "password" not in body and "password_hash" not in body


def test_registro_con_correo_duplicado_devuelve_409(anon_api):
    datos = _nuevo_usuario()
    assert anon_api.post("/api/auth/register", json=datos).status_code == 201
    assert anon_api.post("/api/auth/register", json=datos).status_code == 409


def test_registro_con_datos_invalidos_devuelve_422(anon_api):
    r = anon_api.post(
        "/api/auth/register", json={"nombre": "X", "email": "no-es-correo", "password": "123"}
    )
    assert r.status_code == 422


def test_login_correcto_devuelve_token(anon_api, credenciales):
    r = anon_api.post(
        "/api/auth/login",
        json={"email": credenciales["email"], "password": credenciales["password"]},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"].count(".") == 2  # formato JWT
    assert body["user"]["email"] == credenciales["email"]


def test_login_con_contrasena_incorrecta_devuelve_401(anon_api, credenciales):
    r = anon_api.post(
        "/api/auth/login", json={"email": credenciales["email"], "password": "incorrecta"}
    )
    assert r.status_code == 401


def test_login_con_usuario_inexistente_devuelve_401(anon_api):
    r = anon_api.post(
        "/api/auth/login", json={"email": "nadie@test.local", "password": "Secreta1"}
    )
    assert r.status_code == 401


def test_me_devuelve_usuario_actual(api, credenciales):
    r = api.get("/api/auth/me")
    assert r.status_code == 200
    assert r.json()["email"] == credenciales["email"]


def test_endpoints_protegidos_exigen_token(anon_api):
    for path in ("/api/tasks", "/api/users", "/api/auth/me"):
        assert anon_api.get(path).status_code == 401, path


def test_token_invalido_es_rechazado(anon_api):
    r = anon_api.get("/api/tasks", headers={"Authorization": "Bearer token.falso.123"})
    assert r.status_code == 401
