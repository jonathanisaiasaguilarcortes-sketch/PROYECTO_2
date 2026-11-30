"""Crea (o reemplaza) el dashboard "Proyecto 2 - Observabilidad" en OpenObserve.

Uso: O2_URL=http://IP:5080 O2_USER=... O2_PASSWORD=... python scripts/o2_dashboard.py
"""
import os
import sys
import uuid

import requests

URL = os.environ["O2_URL"].rstrip("/")
ORG = os.getenv("O2_ORG", "default")
AUTH = (os.environ["O2_USER"], os.environ["O2_PASSWORD"])
TITLE = "Proyecto 2 - Observabilidad"
GRID_W = int(os.getenv("O2_GRID_COLS", "192"))  # ancho total de la cuadrícula del dashboard
ROW_H = int(os.getenv("O2_ROW_H", "9"))

EMPTY_FILTER = {"filterType": "group", "logicalOperator": "AND", "conditions": []}


def axis(alias, label=None):
    return {"label": label or alias, "alias": alias, "column": alias, "color": None,
            "isDerived": False, "type": "build"}


def promql(title, query, legend, unit=None, kind="line", stream="", y_min=None, y_max=None):
    return {
        "type": kind, "title": title, "queryType": "promql",
        "config": {"show_legends": True, "legends_position": "bottom", "unit": unit,
                   "decimals": 2, "y_axis_min": y_min, "y_axis_max": y_max,
                   "connect_nulls": True, "line_thickness": 1.5},
        "queries": [{
            "query": query, "customQuery": True, "vrlFunctionQuery": "",
            "fields": {"stream": stream, "stream_type": "metrics", "x": [], "y": [], "z": [],
                       "breakdown": [], "filter": EMPTY_FILTER},
            "config": {"promql_legend": legend, "layer_type": "scatter", "weight_fixed": 1,
                       "limit": 0, "min": 0, "max": 100},
        }],
    }


def sql(title, query, stream, stream_type="logs", kind="table", x=(), y=(), breakdown=(),
        unit=None, decimals=0):
    return {
        "type": kind, "title": title, "queryType": "sql",
        "config": {"show_legends": True, "legends_position": "bottom", "unit": unit,
                   "decimals": decimals, "wrap_table_cells": True, "table_pagination": False},
        "queries": [{
            "query": query, "customQuery": True, "vrlFunctionQuery": "",
            "fields": {"stream": stream, "stream_type": stream_type,
                       "x": [axis(a) for a in x], "y": [axis(a) for a in y], "z": [],
                       "breakdown": [axis(a) for a in breakdown], "filter": EMPTY_FILTER},
            "config": {"promql_legend": "", "layer_type": "scatter", "weight_fixed": 1,
                       "limit": 0, "min": 0, "max": 100},
        }],
    }


# (panel, ancho en fracción de la fila, alto en filas)
ROWS = [
    # --- Servidor EC2 ---
    [
        (promql("CPU de la instancia EC2 (%)",
                '(1 - avg(system_cpu_utilization{state="idle"})) * 100', "CPU %",
                unit="percent", stream="system_cpu_utilization", y_min=0, y_max=100), 1 / 3),
        (promql("Memoria RAM de la instancia EC2 (%)",
                'avg(system_memory_utilization{state="used"}) * 100', "RAM %",
                unit="percent", stream="system_memory_utilization", y_min=0, y_max=100), 1 / 3),
        (promql("Ancho de banda de red (bytes/s)",
                "sum by (direction) (rate(system_network_io[1m]))", "{direction}",
                unit="bps", stream="system_network_io"), 1 / 3),
    ],
    [
        (promql("Carga del sistema (load average 1m)", "avg(system_cpu_load_average_1m)",
                "load 1m", stream="system_cpu_load_average_1m"), 1 / 3),
        (sql("Temperatura del host (°C)",
             'SELECT histogram(_timestamp) AS x_axis_1, sensor AS breakdown_1, '
             'avg(temperatura_c) AS y_axis_1 FROM "ec2_temperatura" '
             "WHERE disponible = true AND temperatura_c > -40 AND temperatura_c < 150 "
             "GROUP BY x_axis_1, breakdown_1 ORDER BY x_axis_1",
             "ec2_temperatura", kind="line", x=["x_axis_1"], y=["y_axis_1"],
             breakdown=["breakdown_1"], decimals=1), 1 / 3),
        (sql("Estado de sensores de temperatura",
             'SELECT disponible, sensor, count(*) AS lecturas FROM "ec2_temperatura" '
             "WHERE temperatura_c IS NULL OR (temperatura_c > -40 AND temperatura_c < 150) "
             "GROUP BY disponible, sensor",
             "ec2_temperatura", x=["disponible", "sensor"], y=["lecturas"]), 1 / 3),
    ],
    # --- Aplicación ---
    [
        (promql("Peticiones por segundo por endpoint",
                "sum by (endpoint) (rate(http_requests_total[1m]))", "{endpoint}",
                stream="http_requests_total"), 1 / 3),
        (promql("Latencia p95 por endpoint (ms)",
                "histogram_quantile(0.95, sum by (le, endpoint) "
                "(rate(http_request_duration_ms_bucket[5m])))", "{endpoint}",
                unit="milliseconds", stream="http_request_duration_ms_bucket"), 1 / 3),
        (promql("Errores HTTP por endpoint y statusCode (por s)",
                "sum by (endpoint, statuscode) (rate(http_errors_total[5m]))",
                "{endpoint} {statuscode}", stream="http_errors_total"), 1 / 3),
    ],
    [
        (sql("Trazas recientes de peticiones HTTP",
             'SELECT _timestamp, trace_id, operation_name, duration AS duracion_us, '
             'span_status FROM "default" WHERE span_kind = \'2\' OR span_kind = \'SERVER\' '
             "ORDER BY _timestamp DESC LIMIT 50",
             "default", stream_type="traces",
             x=["_timestamp", "trace_id", "operation_name"], y=["duracion_us", "span_status"]),
         1 / 2),
        (sql("Logs de la aplicación (operación y excepciones)",
             'SELECT _timestamp, severity, body, endpoint, statuscode FROM "default" '
             "ORDER BY _timestamp DESC LIMIT 50",
             "default", x=["_timestamp", "severity", "body"], y=["endpoint", "statuscode"]),
         1 / 2),
    ],
    # --- CI/CD ---
    [
        (sql("Ejecuciones del pipeline CI/CD (pruebas y despliegues)",
             'SELECT _timestamp, evento, resultado, rama, usuario, commit, run_url '
             'FROM "cicd_pipeline" ORDER BY _timestamp DESC LIMIT 50',
             "cicd_pipeline", x=["_timestamp", "evento", "resultado", "rama"],
             y=["usuario", "commit", "run_url"]), 1 / 2),
        (sql("Peticiones de las pruebas: T.R. promedio por método y endpoint",
             'SELECT metodo, endpoint, round(avg(tiempo_respuesta_ms), 2) AS tr_promedio_ms, '
             'CAST(max(status_code) AS VARCHAR) AS status_code, count(*) AS peticiones '
             'FROM "cicd_pruebas" WHERE tipo LIKE \'peticion%\' '
             "GROUP BY metodo, endpoint ORDER BY peticiones DESC",
             "cicd_pruebas", x=["metodo", "endpoint"],
             y=["tr_promedio_ms", "status_code", "peticiones"], decimals=2), 1 / 2),
    ],
    # --- Alertas ---
    [
        (sql("Alertas operativas disparadas",
             'SELECT _timestamp, alerta, stream, condicion, conteo, inicio, fin '
             'FROM "alertas_disparadas" ORDER BY _timestamp DESC LIMIT 50',
             "alertas_disparadas", x=["_timestamp", "alerta", "stream"],
             y=["condicion", "conteo", "inicio", "fin"]), 1),
    ],
]

HEIGHTS = [14, 14, 14, 18, 18, 12]


def build():
    panels, y, n = [], 0, 1
    for row, h in zip(ROWS, HEIGHTS):
        x = 0
        for panel, frac in row:
            w = round(GRID_W * frac)
            panel.update({"id": f"Panel_ID{uuid.uuid4().hex[:8]}", "description": "",
                          "htmlContent": "", "markdownContent": "",
                          "layout": {"x": x, "y": y, "w": w, "h": h * ROW_H // 9, "i": n}})
            panels.append(panel)
            x += w
            n += 1
        y += h * ROW_H // 9
    return {
        "version": 8,
        "title": TITLE,
        "description": "Servidor EC2, aplicación (logs, métricas, trazas) y pipeline CI/CD",
        "tabs": [{"tabId": "default", "name": "General", "panels": panels}],
        "variables": {"list": [], "showDynamicFilters": False},
        "defaultDatetimeDuration": {"type": "relative", "relativeTimePeriod": "1h",
                                    "startTime": None, "endTime": None},
        "defaultRefreshInterval": 30,
    }


def main():
    base = f"{URL}/api/{ORG}/dashboards"
    existing = requests.get(base, auth=AUTH, timeout=15).json().get("dashboards", [])
    for d in existing:
        if d.get("title") == TITLE:
            requests.delete(f"{base}/{d['dashboard_id']}", auth=AUTH, timeout=15)
    r = requests.post(base, json=build(), auth=AUTH, timeout=15)
    print(r.status_code, r.text[:400])
    return 0 if r.ok else 1


if __name__ == "__main__":
    sys.exit(main())
