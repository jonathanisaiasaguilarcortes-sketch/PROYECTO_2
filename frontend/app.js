const API = "/api";
const list = document.getElementById("task-list");
const empty = document.getElementById("empty");
const errorBox = document.getElementById("error");

function showError(msg) {
  errorBox.textContent = msg;
  errorBox.hidden = !msg;
}

async function request(path, options = {}) {
  const res = await fetch(API + path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) throw new Error(`Error ${res.status}`);
  return res.status === 204 ? null : res.json();
}

function render(tasks) {
  list.innerHTML = "";
  empty.hidden = tasks.length > 0;
  for (const t of tasks) {
    const li = document.createElement("li");
    li.dataset.testid = "task-item";
    li.dataset.id = t.id;
    li.className = t.done ? "hecha" : "";

    const check = document.createElement("input");
    check.type = "checkbox";
    check.checked = t.done;
    check.dataset.testid = "task-toggle";
    check.addEventListener("change", () => update(t.id, { done: check.checked }));

    const span = document.createElement("span");
    span.textContent = t.title;
    span.dataset.testid = "task-title";

    const del = document.createElement("button");
    del.textContent = "Eliminar";
    del.className = "borrar";
    del.dataset.testid = "task-delete";
    del.addEventListener("click", () => remove(t.id));

    li.append(check, span, del);
    list.appendChild(li);
  }
}

async function load() {
  try {
    render(await request("/tasks"));
    showError("");
  } catch (e) {
    showError("No se pudieron cargar las tareas: " + e.message);
  }
}

async function update(id, data) {
  try { await request(`/tasks/${id}`, { method: "PUT", body: JSON.stringify(data) }); }
  catch (e) { showError(e.message); }
  load();
}

async function remove(id) {
  try { await request(`/tasks/${id}`, { method: "DELETE" }); }
  catch (e) { showError(e.message); }
  load();
}

document.getElementById("task-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const input = document.getElementById("task-input");
  const title = input.value.trim();
  if (!title) return;
  try {
    await request("/tasks", { method: "POST", body: JSON.stringify({ title }) });
    input.value = "";
  } catch (e) {
    showError(e.message);
  }
  load();
});

request("/health")
  .then(() => { document.getElementById("api-status").textContent = "en línea"; })
  .catch(() => { document.getElementById("api-status").textContent = "sin conexión"; });

load();
