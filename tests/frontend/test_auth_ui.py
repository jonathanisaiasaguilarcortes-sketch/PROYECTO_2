"""Pruebas de interfaz: registro, inicio y cierre de sesión."""
import uuid

from playwright.sync_api import Page, expect


def login_ui(page: Page, app_url: str, email: str, password: str) -> None:
    page.goto(app_url)
    page.get_by_test_id("login-email").fill(email)
    page.get_by_test_id("login-password").fill(password)
    page.get_by_test_id("login-submit").click()


def test_sin_sesion_se_muestra_el_login(page: Page, app_url):
    page.goto(app_url)
    expect(page.get_by_test_id("login-form")).to_be_visible()
    expect(page.get_by_test_id("app-view")).to_be_hidden()


def test_registro_y_luego_login(page: Page, app_url):
    sufijo = uuid.uuid4().hex[:8]
    email = f"ui_{sufijo}@test.local"
    page.goto(app_url)
    page.get_by_test_id("tab-register").click()
    page.get_by_test_id("register-nombre").fill(f"Usuario UI {sufijo}")
    page.get_by_test_id("register-email").fill(email)
    page.get_by_test_id("register-password").fill("Secreta1")
    page.get_by_test_id("register-submit").click()

    expect(page.get_by_test_id("auth-msg")).to_contain_text("Cuenta creada")
    expect(page.get_by_test_id("login-email")).to_have_value(email)

    page.get_by_test_id("login-password").fill("Secreta1")
    page.get_by_test_id("login-submit").click()
    expect(page.get_by_test_id("app-view")).to_be_visible()
    expect(page.get_by_test_id("user-name")).to_have_text(f"Usuario UI {sufijo}")


def test_login_incorrecto_muestra_error(page: Page, app_url, credenciales, _api_session):
    login_ui(page, app_url, credenciales["email"], "contrasena-incorrecta")
    expect(page.get_by_test_id("auth-msg")).to_contain_text("incorrectos")
    expect(page.get_by_test_id("app-view")).to_be_hidden()


def test_cerrar_sesion(logged_page: Page):
    logged_page.get_by_test_id("logout").click()
    expect(logged_page.get_by_test_id("login-form")).to_be_visible()
    logged_page.reload()
    expect(logged_page.get_by_test_id("app-view")).to_be_hidden()
