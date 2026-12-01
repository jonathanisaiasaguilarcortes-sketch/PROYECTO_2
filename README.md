# Proyecto Parcial 2 — CI/CD, Pruebas Automatizadas y Observabilidad

Gestor de tareas (FastAPI + PostgreSQL + frontend estático) con:

- **Pruebas** de backend (pytest) y frontend E2E (pytest-playwright).
- **Pipeline** en GitHub Actions que despliega en **AWS EC2** solo si pasan todas las pruebas.
- **Observabilidad** en **OpenObserve**: logs, métricas y trazas vía OpenTelemetry (OTLP), métricas del servidor y eventos del pipeline.

```
git push ─▶ GitHub Actions
             ├─ job test:   docker compose (db+backend+nginx) ─▶ pytest API + Playwright
             │              └─▶ OpenObserve: cicd_pruebas (T.R., statusCode, método, timestamp)
             │                               cicd_pipeline (resultado, commit, rama, usuario)
             └─ job deploy (needs: test) ─SSH─▶ EC2: git pull + docker compose up
                            └─▶ OpenObserve: cicd_pipeline (evento despliegue)

EC2 ─ NGINX :80 (proxy inverso) ─▶ backend 0.0.0.0:8000 ─▶ PostgreSQL
       backend ──OTLP (logs, métricas, trazas)──▶ OpenObserve :5080
       otel-collector (CPU, RAM, red, disco) ─────▶ OpenObserve
       temperature (sensores /sys) ───────────────▶ OpenObserve
```

## Login, registro y CRUD de usuarios

La aplicación exige iniciar sesión. Las contraseñas se guardan con hash PBKDF2-SHA256 (200 000 iteraciones y sal aleatoria) y la sesión usa un token **JWT** (HS256, expira en 120 min) que el frontend envía en `Authorization: Bearer <token>`.

| Método | Endpoint | Acceso | Descripción |
|---|---|---|---|
| POST | `/api/auth/register` | público | Crear cuenta (`nombre`, `email`, `password` ≥ 6) |
| POST | `/api/auth/login` | público | Devuelve `access_token` y datos del usuario |
| GET | `/api/auth/me` | con sesión | Usuario actual |
| GET / POST | `/api/users` | con sesión | Listar / crear usuarios |
| GET / PUT / DELETE | `/api/users/{id}` | con sesión | Consultar / editar / eliminar (no se puede eliminar el propio usuario) |
| GET / POST | `/api/tasks` | con sesión | Listar / crear tareas |
| GET / PUT / DELETE | `/api/tasks/{id}` | con sesión | Consultar / editar / eliminar tarea |
| GET | `/api/health` | público | Estado de la API y la base de datos |

La clave `JWT_SECRET` se define en `.env`; en EC2 el pipeline la genera aleatoriamente la primera vez.

## Estructura

| Ruta | Contenido |
|---|---|
| `backend/` | API FastAPI (login JWT, CRUD de usuarios y tareas) instrumentada con OpenTelemetry |
| `frontend/` | Interfaz web (HTML/JS) servida por NGINX |
| `nginx/nginx.conf` | Proxy inverso `/api/` → backend |
| `otel/collector.yaml` | OTel Collector: métricas del host EC2 |
| `monitor/` | Envío de temperatura del host |
| `tests/` | `backend/` (pytest + requests), `frontend/` (pytest-playwright) |
| `scripts/o2_event.py` | Registra eventos del pipeline en OpenObserve |
| `.github/workflows/ci-cd.yml` | Pipeline CI/CD |

## Ejecutar en local

```bash
cp .env.example .env
docker compose --profile monitoring up -d --build
# App: http://localhost   ·   OpenObserve: http://localhost:5080

python -m venv .venv && .venv/Scripts/pip install -r tests/requirements.txt   # Linux/Mac: .venv/bin/pip
.venv/Scripts/python -m playwright install chromium
.venv/Scripts/python -m pytest
```

## Puesta en marcha en AWS EC2

1. **Instancia**: Ubuntu 24.04, `t3.small` o mayor (OpenObserve necesita ~1 GB de RAM).
   **Security Group** de entrada: `22` (SSH), `80` (app), `5080` (OpenObserve).
2. **Instalar Docker** en la instancia:
   ```bash
   curl -fsSL https://get.docker.com | sudo sh
   sudo usermod -aG docker $USER && newgrp docker
   ```
3. **Clonar el repositorio** en `~/app` y crear el `.env`:
   ```bash
   git clone https://github.com/<usuario>/<repo>.git ~/app
   cd ~/app && cp .env.example .env && nano .env   # cambiar contraseñas
   docker compose --profile monitoring up -d --build
   ```
   La contraseña de OpenObserve debe tener mayúscula, minúscula, dígito y carácter especial.
4. **Secrets en GitHub** (Settings → Secrets and variables → Actions):

   | Secret | Valor |
   |---|---|
   | `EC2_HOST` | IP pública o DNS de la instancia |
   | `EC2_USER` | `ubuntu` |
   | `EC2_SSH_KEY` | Contenido completo del `.pem` |
   | `O2_URL` | `http://<IP-EC2>:5080` |
   | `O2_USER` / `O2_PASSWORD` | Los mismos del `.env` de EC2 |
   | `O2_ORG` | `default` |

A partir de ahí, cada `push` a `main` ejecuta las pruebas y, solo si pasan, despliega.

## Streams en OpenObserve

| Stream | Tipo | Contenido |
|---|---|---|
| `default` | logs | Logs estructurados de la app y excepciones (`event`, `endpoint`, `statuscode`, `duration_ms`) |
| `default` | traces | Trazas por petición: span HTTP → spans SQL (`SELECT/INSERT/UPDATE/DELETE`) |
| `http_request_duration_ms`, `http_requests_total`, `http_errors_total` | metrics | Latencia, volumen y errores por `endpoint`, `method` y `statuscode` |
| `system_cpu_utilization`, `system_memory_utilization`, `system_network_io`, … | metrics | Recursos del host EC2 |
| `ec2_temperatura` | logs | Temperatura por sensor (`disponible=false` si el host no tiene sensores) |
| `cicd_pipeline` | logs | Eventos `pruebas` / `despliegue`: resultado, commit, rama, usuario, enlace al run |
| `cicd_pruebas` | logs | Resultado por prueba y cada petición: método, endpoint, status, T.R., timestamp |
| `alertas_disparadas` | logs | Registro de cada alerta disparada |

> OpenObserve convierte los nombres de campos a minúsculas (`statusCode` → `statuscode`).

## Dashboard y alertas automáticos (RF-05 / RF-06)

Ambos se crean por la API de OpenObserve con los scripts del repositorio:

```bash
export O2_URL=http://<IP-EC2>:5080 O2_USER=... O2_PASSWORD=...
python scripts/o2_dashboard.py   # dashboard "Proyecto 2 - Observabilidad" (14 paneles)
python scripts/o2_alerts.py      # 5 alertas + destino webhook
```

Alertas creadas: `pipeline_fallido`, `errores_5xx_aplicacion`, `latencia_alta_aplicacion`,
`cpu_alta_ec2` (> 80 %) y `ram_alta_ec2` (> 85 %). El destino es un webhook hacia el propio
OpenObserve (stream `alertas_disparadas`), visible en el último panel del dashboard. Se puede
agregar un destino de Slack o correo desde *Alerts → Destinations*.

## Consultas usadas en los paneles

**Servidor EC2** (paneles de métricas en PromQL):

| Panel | Consulta |
|---|---|
| CPU % | `(1 - avg(system_cpu_utilization{state="idle"})) * 100` |
| RAM % | `avg(system_memory_utilization{state="used"}) * 100` |
| Ancho de banda (B/s) | `sum by (direction) (rate(system_network_io[1m]))` |
| Carga | `system_cpu_load_average_1m` |
| Temperatura (°C) | SQL sobre `ec2_temperatura`: `SELECT histogram(_timestamp) AS t, sensor, avg(temperatura_c) AS c FROM "ec2_temperatura" WHERE disponible = true GROUP BY t, sensor` |

**Aplicación**:

| Panel | Consulta |
|---|---|
| Latencia p95 por endpoint | `histogram_quantile(0.95, sum by (le, endpoint) (rate(http_request_duration_ms_bucket[5m])))` |
| Peticiones/s por endpoint | `sum by (endpoint) (rate(http_requests_total[1m]))` |
| Errores por endpoint y status | `sum by (endpoint, statuscode) (rate(http_errors_total[5m]))` |

**CI/CD** (SQL sobre logs):

```sql
SELECT _timestamp, evento, resultado, rama, usuario, commit FROM "cicd_pipeline" ORDER BY _timestamp DESC
SELECT metodo, endpoint, avg(tiempo_respuesta_ms) AS tr_ms, count(*) AS n FROM "cicd_pruebas" WHERE tipo = 'peticion' GROUP BY metodo, endpoint
```

**Alertas** (Alerts → Add alert):

- Pipeline fallido: stream `cicd_pipeline`, condición `resultado = 'failure'`.
- Errores 5xx: stream `default` (logs), condición `statuscode >= 500`.
- CPU alta: `(1 - avg(system_cpu_utilization{state="idle"})) * 100 > 80`.

## Demostración de los criterios de aceptación

1. **Commit con error**: por ejemplo, cambiar en `backend/app/main.py` `return {"status": "ok"}` por `{"status": "roto"}`. Falla `test_health`, el evento `pruebas=failure` llega a `cicd_pipeline` y el job `deploy` se omite (no hay SSH).
2. **Commit válido**: se revierte el cambio. Las pruebas pasan, se ejecuta el despliegue y llega `despliegue=success`.
3. En OpenObserve se ven a la vez los logs del pipeline, las trazas y el dashboard de CPU, RAM, ancho de banda y temperatura.

## Nota sobre la temperatura

Las instancias EC2 virtualizadas normalmente **no exponen sensores térmicos** al sistema operativo. Las instancias `*.metal` sí los exponen. El servicio `temperature` lee `/sys/class/thermal` y `/sys/class/hwmon`. Si no hay sensores, registra `disponible=false` en lugar de inventar valores, y esto debe documentarse en el reporte.
