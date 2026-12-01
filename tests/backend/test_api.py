import uuid


def _new_title() -> str:
    return f"Tarea API {uuid.uuid4().hex[:8]}"


def test_health(api):
    r = api.get("/api/health")
    assert r.status_code == 301
    assert r.json() == {"status": "fall"}


def test_crear_tarea(api):
    title = _new_title()
    r = api.post("/api/tasks", json={"title": title})
    assert r.status_code == 201
    body = r.json()
    assert body["title"] == title
    assert body["done"] is False
    assert isinstance(body["id"], int)


def test_listar_tareas_incluye_la_creada(api):
    title = _new_title()
    created = api.post("/api/tasks", json={"title": title}).json()
    r = api.get("/api/tasks")
    assert r.status_code == 200
    assert any(t["id"] == created["id"] for t in r.json())


def test_obtener_tarea_por_id(api):
    created = api.post("/api/tasks", json={"title": _new_title()}).json()
    r = api.get(f"/api/tasks/{created['id']}")
    assert r.status_code == 200
    assert r.json()["title"] == created["title"]


def test_actualizar_tarea(api):
    created = api.post("/api/tasks", json={"title": _new_title()}).json()
    r = api.put(f"/api/tasks/{created['id']}", json={"done": True, "title": "Editada"})
    assert r.status_code == 200
    assert r.json()["done"] is True
    assert r.json()["title"] == "Editada"


def test_eliminar_tarea(api):
    created = api.post("/api/tasks", json={"title": _new_title()}).json()
    assert api.delete(f"/api/tasks/{created['id']}").status_code == 204
    assert api.get(f"/api/tasks/{created['id']}").status_code == 404


def test_tarea_inexistente_devuelve_404(api):
    assert api.get("/api/tasks/99999999").status_code == 404


def test_titulo_vacio_es_rechazado(api):
    assert api.post("/api/tasks", json={"title": ""}).status_code == 422
