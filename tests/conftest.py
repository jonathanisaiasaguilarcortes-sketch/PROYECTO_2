"""Fixtures compartidas y envío de resultados de pruebas a OpenObserve.

Por cada petición HTTP de las pruebas se registra: tiempo de respuesta (T.R.),
statusCode, método (GET/POST/...), endpoint y timestamp. Al terminar la sesión,
si existe O2_URL, se envía todo a OpenObserve junto con commit, rama y usuario.
"""
import os
import time
import uuid
from datetime import datetime, timezone

import pytest
import requests

APP_URL = os.getenv("APP_URL", "http://localhost").rstrip("/")

REQUEST_RECORDS: list[dict] = []
TEST_RECORDS: list[dict] = []


def _ci_context() -> dict:
    return {
        "commit": os.getenv("GITHUB_SHA", "local"),
        "rama": os.getenv("GITHUB_REF_NAME", "local"),
        "usuario": os.getenv("GITHUB_ACTOR", os.getenv("USERNAME", "local")),
        "run_id": os.getenv("GITHUB_RUN_ID", "local"),
        "repositorio": os.getenv("GITHUB_REPOSITORY", "local"),
    }


class RecordingSession(requests.Session):
    """Session de requests que registra métricas de cada petición."""

    current_test = ""

    def request(self, method, url, *args, **kwargs):
        if url.startswith("/"):
            url = APP_URL + url
        timestamp = datetime.now(timezone.utc).isoformat()
        start = time.perf_counter()
        status = 0
        try:
            resp = super().request(method, url, *args, timeout=kwargs.pop("timeout", 10), **kwargs)
            status = resp.status_code
            return resp
        finally:
            REQUEST_RECORDS.append({
                "tipo": "peticion",
                "prueba": self.current_test,
                "metodo": method.upper(),
                "endpoint": url.replace(APP_URL, ""),
                "status_code": status,
                "tiempo_respuesta_ms": round((time.perf_counter() - start) * 1000, 2),
                "timestamp": timestamp,
            })


@pytest.fixture(scope="session")
def app_url() -> str:
    return APP_URL


@pytest.fixture(scope="session")
def credenciales() -> dict:
    """Usuario de prueba único por ejecución (se registra al iniciar la sesión)."""
    sufijo = uuid.uuid4().hex[:8]
    return {
        "nombre": f"Usuario Pruebas {sufijo}",
        "email": f"pruebas_{sufijo}@test.local",
        "password": "Clave.Prueba1",
    }


@pytest.fixture(scope="session")
def _api_session(credenciales):
    """Sesión HTTP autenticada con el token JWT del usuario de prueba."""
    with RecordingSession() as s:
        s.current_test = "setup:registro_y_login"
        r = s.post("/api/auth/register", json=credenciales)
        assert r.status_code == 201, r.text
        r = s.post(
            "/api/auth/login",
            json={"email": credenciales["email"], "password": credenciales["password"]},
        )
        assert r.status_code == 200, r.text
        s.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        yield s


@pytest.fixture(scope="session")
def _anon_session():
    with RecordingSession() as s:
        yield s


@pytest.fixture
def api(_api_session, request):
    """Cliente HTTP con sesión iniciada."""
    _api_session.current_test = request.node.nodeid
    return _api_session


@pytest.fixture
def anon_api(_anon_session, request):
    """Cliente HTTP sin token (para probar que se exige login)."""
    _anon_session.current_test = request.node.nodeid
    return _anon_session


@pytest.fixture
def logged_page(page, app_url, credenciales, _api_session):
    """Página de Playwright con la sesión ya iniciada desde el formulario de login."""
    from playwright.sync_api import expect

    page.goto(app_url)
    page.get_by_test_id("login-email").fill(credenciales["email"])
    page.get_by_test_id("login-password").fill(credenciales["password"])
    page.get_by_test_id("login-submit").click()
    expect(page.get_by_test_id("app-view")).to_be_visible()
    return page


@pytest.fixture(autouse=True)
def _record_browser_requests(request):
    """En pruebas Playwright, registra las llamadas del navegador a /api."""
    if "page" not in request.fixturenames:
        yield
        return
    page = request.getfixturevalue("page")

    def on_finished(req):
        if "/api/" not in req.url:
            return
        resp = req.response()
        timing = req.timing
        REQUEST_RECORDS.append({
            "tipo": "peticion_navegador",
            "prueba": request.node.nodeid,
            "metodo": req.method,
            "endpoint": req.url.replace(APP_URL, ""),
            "status_code": resp.status if resp else 0,
            "tiempo_respuesta_ms": round(max(timing.get("responseEnd", 0), 0), 2),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    page.on("requestfinished", on_finished)
    yield


def pytest_collection_modifyitems(items):
    for item in items:
        path = str(item.fspath).replace("\\", "/")
        if "/tests/backend/" in path:
            item.add_marker(pytest.mark.backend)
        elif "/tests/frontend/" in path:
            item.add_marker(pytest.mark.frontend)


def pytest_runtest_logreport(report):
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        TEST_RECORDS.append({
            "tipo": "prueba",
            "prueba": report.nodeid,
            "capa": "frontend" if "tests/frontend" in report.nodeid else "backend",
            "resultado": report.outcome,
            "duracion_ms": round(report.duration * 1000, 2),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })


def pytest_sessionfinish(session, exitstatus):
    o2_url = os.getenv("O2_URL", "").rstrip("/")
    if not o2_url:
        return
    org = os.getenv("O2_ORG", "default")
    auth = (os.getenv("O2_USER", ""), os.getenv("O2_PASSWORD", ""))
    ctx = _ci_context()
    records = [{**r, **ctx} for r in TEST_RECORDS + REQUEST_RECORDS]
    if not records:
        return
    try:
        resp = requests.post(
            f"{o2_url}/api/{org}/cicd_pruebas/_json", json=records, auth=auth, timeout=15
        )
        print(f"\n[OpenObserve] {len(records)} registros enviados -> HTTP {resp.status_code}")
    except requests.RequestException as exc:
        print(f"\n[OpenObserve] No se pudieron enviar los resultados: {exc}")
