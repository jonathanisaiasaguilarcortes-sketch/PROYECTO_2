"""Pruebas de interfaz del CRUD de usuarios."""
import uuid

from playwright.sync_api import Page, expect


def _fila(page: Page, texto: str):
    return page.get_by_test_id("user-row").filter(has_text=texto)


def _crear(page: Page) -> str:
    email = f"ui_crud_{uuid.uuid4().hex[:8]}@test.local"
    page.get_by_test_id("nav-usuarios").click()
    page.get_by_test_id("user-nombre").fill("Usuario Creado UI")
    page.get_by_test_id("user-email").fill(email)
    page.get_by_test_id("user-password").fill("Secreta1")
    page.get_by_test_id("user-save").click()
    expect(_fila(page, email)).to_be_visible()
    return email


def test_listar_usuarios_muestra_el_actual(logged_page: Page, credenciales):
    logged_page.get_by_test_id("nav-usuarios").click()
    expect(_fila(logged_page, credenciales["email"])).to_be_visible()


def test_crear_usuario_desde_la_interfaz(logged_page: Page):
    _crear(logged_page)


def test_editar_usuario_desde_la_interfaz(logged_page: Page):
    page = logged_page
    email = _crear(page)
    _fila(page, email).get_by_test_id("user-edit").click()
    expect(page.get_by_test_id("user-form-title")).to_contain_text("Editar usuario")
    page.get_by_test_id("user-nombre").fill("Nombre Editado UI")
    page.get_by_test_id("user-save").click()
    expect(_fila(page, email).get_by_test_id("user-row-nombre")).to_have_text("Nombre Editado UI")


def test_eliminar_usuario_desde_la_interfaz(logged_page: Page):
    page = logged_page
    email = _crear(page)
    page.once("dialog", lambda d: d.accept())  # confirmar la eliminación
    _fila(page, email).get_by_test_id("user-delete").click()
    expect(_fila(page, email)).to_have_count(0)
