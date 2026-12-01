"""Pruebas de interfaz de las tareas (requieren sesión iniciada)."""
import uuid

from playwright.sync_api import Page, expect


def _item(page: Page, title: str):
    return page.get_by_test_id("task-item").filter(has_text=title)


def _add(page: Page, title: str) -> None:
    page.get_by_test_id("task-input").fill(title)
    page.get_by_test_id("task-add").click()
    expect(_item(page, title)).to_be_visible()


def test_pagina_carga_y_api_en_linea(page: Page, app_url):
    page.goto(app_url)
    expect(page).to_have_title("Gestor de Tareas")
    expect(page.get_by_test_id("titulo")).to_have_text("Gestor de Tareas")
    expect(page.get_by_test_id("api-status")).to_have_text("en línea")


def test_agregar_tarea(logged_page: Page):
    title = f"Tarea UI {uuid.uuid4().hex[:8]}"
    _add(logged_page, title)
    expect(logged_page.get_by_test_id("task-input")).to_have_value("")


def test_marcar_tarea_como_hecha(logged_page: Page):
    page = logged_page
    title = f"Tarea UI {uuid.uuid4().hex[:8]}"
    _add(page, title)
    _item(page, title).get_by_test_id("task-toggle").check()
    expect(_item(page, title)).to_have_class("hecha")
    page.reload()  # la sesión se conserva tras recargar
    expect(_item(page, title).get_by_test_id("task-toggle")).to_be_checked()


def test_eliminar_tarea(logged_page: Page):
    title = f"Tarea UI {uuid.uuid4().hex[:8]}"
    _add(logged_page, title)
    _item(logged_page, title).get_by_test_id("task-delete").click()
    expect(_item(logged_page, title)).to_have_count(0)
