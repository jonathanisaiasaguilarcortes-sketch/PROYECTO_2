const API = "/api";
const $ = (id) => document.getElementById(id);
const TOKEN_KEY = "token";
const USER_KEY = "usuario";

// ------------------------------------------------------------------
// Utilidades
// ------------------------------------------------------------------
function showError(msg) {
  $("error").textContent = msg;
  $("error").hidden = !msg;
}

function showAuthMsg(msg, ok = false) {
  const box = $("auth-msg");
  box.textContent = msg;
  box.className = ok ? "mensaje ok" : "mensaje error";
  box.hidden = !msg;
}

async function request(path, options = {}) {
  const headers = { "Content-Type": "application/json" };
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(API + path, { ...options, headers });
  if (res.status === 401 && !path.startsWith("/auth/")) {
    logout("Tu sesión expiró, inicia sesión de nuevo.");
    throw new Error("Sesión expirada");
  }
  if (!res.ok) {
    let detail = `Error ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = "Datos inválidos: revisa los campos";
    } catch (_) { /* sin cuerpo JSON */ }
    throw new Error(detail);
  }
  return res.status === 204 ? null : res.json();
}

function switchTab(active, inactive) {
  active.classList.add("activa");
  inactive.classList.remove("activa");
}

// ------------------------------------------------------------------
// Sesión: login, registro y cierre
// ------------------------------------------------------------------
function currentUser() {
  try { return JSON.parse(localStorage.getItem(USER_KEY)); } catch (_) { return null; }
}

function showApp() {
  const user = currentUser();
  $("auth-view").hidden = true;
  $("app-view").hidden = false;
  $("user-name").textContent = user ? user.nombre : "";
  showTareas();
}

function showAuth() {
  $("app-view").hidden = true;
  $("auth-view").hidden = false;
}

function logout(msg = "") {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
  showAuth();
  showAuthMsg(msg);
}

$("tab-login").addEventListener("click", () => {
  switchTab($("tab-login"), $("tab-register"));
  $("login-form").hidden = false;
  $("register-form").hidden = true;
  showAuthMsg("");
});

$("tab-register").addEventListener("click", () => {
  switchTab($("tab-register"), $("tab-login"));
  $("login-form").hidden = true;
  $("register-form").hidden = false;
  showAuthMsg("");
});

$("login-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  try {
    const data = await request("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email: $("login-email").value.trim(), password: $("login-password").value }),
    });
    localStorage.setItem(TOKEN_KEY, data.access_token);
    localStorage.setItem(USER_KEY, JSON.stringify(data.user));
    $("login-form").reset();
    showAuthMsg("");
    showApp();
  } catch (e) {
    showAuthMsg(e.message);
  }
});

$("register-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  try {
    const email = $("register-email").value.trim();
    await request("/auth/register", {
      method: "POST",
      body: JSON.stringify({
        nombre: $("register-nombre").value.trim(),
        email,
        password: $("register-password").value,
      }),
    });
    $("register-form").reset();
    $("tab-login").click();
    $("login-email").value = email;
    showAuthMsg("Cuenta creada. Ahora inicia sesión.", true);
  } catch (e) {
    showAuthMsg(e.message);
  }
});

$("logout").addEventListener("click", () => logout());

// ------------------------------------------------------------------
// Navegación entre Tareas y Usuarios
// ------------------------------------------------------------------
function showTareas() {
  switchTab($("nav-tareas"), $("nav-usuarios"));
  $("tareas-view").hidden = false;
  $("usuarios-view").hidden = true;
  showError("");
  loadTasks();
}

function showUsuarios() {
  switchTab($("nav-usuarios"), $("nav-tareas"));
  $("tareas-view").hidden = true;
  $("usuarios-view").hidden = false;
  showError("");
  resetUserForm();
  loadUsers();
}

$("nav-tareas").addEventListener("click", showTareas);
$("nav-usuarios").addEventListener("click", showUsuarios);

// ------------------------------------------------------------------
// Tareas
// ------------------------------------------------------------------
function renderTasks(tasks) {
  const list = $("task-list");
  list.innerHTML = "";
  $("empty").hidden = tasks.length > 0;
  for (const t of tasks) {
    const li = document.createElement("li");
    li.dataset.testid = "task-item";
    li.dataset.id = t.id;
    li.className = t.done ? "hecha" : "";

    const check = document.createElement("input");
    check.type = "checkbox";
    check.checked = t.done;
    check.dataset.testid = "task-toggle";
    check.addEventListener("change", () => updateTask(t.id, { done: check.checked }));

    const span = document.createElement("span");
    span.textContent = t.title;
    span.dataset.testid = "task-title";

    const del = document.createElement("button");
    del.textContent = "Eliminar";
    del.className = "borrar";
    del.dataset.testid = "task-delete";
    del.addEventListener("click", () => removeTask(t.id));

    li.append(check, span, del);
    list.appendChild(li);
  }
}

async function loadTasks() {
  try {
    renderTasks(await request("/tasks"));
  } catch (e) {
    showError("No se pudieron cargar las tareas: " + e.message);
  }
}

async function updateTask(id, data) {
  try { await request(`/tasks/${id}`, { method: "PUT", body: JSON.stringify(data) }); }
  catch (e) { showError(e.message); }
  loadTasks();
}

async function removeTask(id) {
  try { await request(`/tasks/${id}`, { method: "DELETE" }); }
  catch (e) { showError(e.message); }
  loadTasks();
}

$("task-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const input = $("task-input");
  const title = input.value.trim();
  if (!title) return;
  try {
    await request("/tasks", { method: "POST", body: JSON.stringify({ title }) });
    input.value = "";
    showError("");
  } catch (e) {
    showError(e.message);
  }
  loadTasks();
});

// ------------------------------------------------------------------
// Usuarios (CRUD)
// ------------------------------------------------------------------
function resetUserForm() {
  $("user-form").reset();
  $("user-id").value = "";
  $("user-form-title").textContent = "Nuevo usuario";
  $("user-password-label").textContent = "Contraseña";
  $("user-password").required = true;
  $("user-cancel").hidden = true;
}

function editUser(u) {
  $("user-id").value = u.id;
  $("user-nombre").value = u.nombre;
  $("user-email").value = u.email;
  $("user-password").value = "";
  $("user-password").required = false;
  $("user-password-label").textContent = "Nueva contraseña (opcional)";
  $("user-form-title").textContent = `Editar usuario #${u.id}`;
  $("user-cancel").hidden = false;
  $("user-nombre").focus();
}

function renderUsers(users) {
  const me = currentUser();
  const body = $("user-list");
  body.innerHTML = "";
  for (const u of users) {
    const tr = document.createElement("tr");
    tr.dataset.testid = "user-row";
    tr.dataset.id = u.id;

    for (const [value, testid] of [[u.id, "user-row-id"], [u.nombre, "user-row-nombre"], [u.email, "user-row-email"]]) {
      const td = document.createElement("td");
      td.textContent = value;
      td.dataset.testid = testid;
      tr.appendChild(td);
    }

    const actions = document.createElement("td");
    actions.className = "acciones";
    const edit = document.createElement("button");
    edit.textContent = "Editar";
    edit.className = "secundario";
    edit.dataset.testid = "user-edit";
    edit.addEventListener("click", () => editUser(u));
    actions.appendChild(edit);

    if (!me || me.id !== u.id) {
      const del = document.createElement("button");
      del.textContent = "Eliminar";
      del.className = "borrar";
      del.dataset.testid = "user-delete";
      del.addEventListener("click", () => removeUser(u));
      actions.appendChild(del);
    }
    tr.appendChild(actions);
    body.appendChild(tr);
  }
}

async function loadUsers() {
  try {
    renderUsers(await request("/users"));
  } catch (e) {
    showError("No se pudieron cargar los usuarios: " + e.message);
  }
}

async function removeUser(u) {
  if (!confirm(`¿Eliminar al usuario ${u.email}?`)) return;
  try {
    await request(`/users/${u.id}`, { method: "DELETE" });
    showError("");
  } catch (e) {
    showError(e.message);
  }
  loadUsers();
}

$("user-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const id = $("user-id").value;
  const data = { nombre: $("user-nombre").value.trim(), email: $("user-email").value.trim() };
  const password = $("user-password").value;
  if (password) data.password = password;
  try {
    if (id) {
      const updated = await request(`/users/${id}`, { method: "PUT", body: JSON.stringify(data) });
      const me = currentUser();
      if (me && me.id === updated.id) {
        localStorage.setItem(USER_KEY, JSON.stringify(updated));
        $("user-name").textContent = updated.nombre;
      }
    } else {
      await request("/users", { method: "POST", body: JSON.stringify(data) });
    }
    resetUserForm();
    showError("");
  } catch (e) {
    showError(e.message);
  }
  loadUsers();
});

$("user-cancel").addEventListener("click", resetUserForm);

// ------------------------------------------------------------------
// Inicio
// ------------------------------------------------------------------
request("/health")
  .then(() => { $("api-status").textContent = "en línea"; })
  .catch(() => { $("api-status").textContent = "sin conexión"; });

if (localStorage.getItem(TOKEN_KEY)) {
  request("/auth/me")
    .then((user) => { localStorage.setItem(USER_KEY, JSON.stringify(user)); showApp(); })
    .catch(() => logout());
} else {
  showAuth();
}
