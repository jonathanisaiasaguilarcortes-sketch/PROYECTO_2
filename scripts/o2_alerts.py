"""Crea las alertas operativas en OpenObserve (RF-06).

Las alertas se envían a un webhook que apunta al propio OpenObserve, así cada
alerta disparada queda registrada en el stream `alertas_disparadas` (visible en
el dashboard). Se puede añadir después un destino de Slack/correo desde la UI.

Uso: O2_URL=http://IP:5080 O2_USER=... O2_PASSWORD=... python scripts/o2_alerts.py
"""
import base64
import json
import os
import sys

import requests

URL = os.environ["O2_URL"].rstrip("/")
ORG = os.getenv("O2_ORG", "default")
USER, PASSWORD = os.environ["O2_USER"], os.environ["O2_PASSWORD"]
AUTH = (USER, PASSWORD)
TEMPLATE = "registro_alerta"
DESTINATION = "registro_en_openobserve"

TEMPLATE_BODY = json.dumps([{
    "alerta": "{alert_name}",
    "stream": "{stream_name}",
    "tipo_stream": "{stream_type}",
    "condicion": "{alert_operator} {alert_threshold}",
    "conteo": "{alert_count}",
    "inicio": "{alert_start_time}",
    "fin": "{alert_end_time}",
    "url": "{alert_url}",
}], ensure_ascii=False)


def sql_alert(name, description, stream, stream_type, sql, period_min, threshold=1,
              operator=">=", silence_min=10):
    return {
        "name": name, "description": description,
        "stream_name": stream, "stream_type": stream_type,
        "is_real_time": False, "enabled": True,
        "query_condition": {"type": "sql", "sql": sql, "conditions": None,
                            "promql": None, "promql_condition": None, "aggregation": None},
        "trigger_condition": {"period": period_min, "operator": operator,
                              "threshold": threshold, "frequency": 1,
                              "frequency_type": "minutes", "silence": silence_min},
        "destinations": [DESTINATION],
    }


def promql_alert(name, description, stream, promql, value, silence_min=10):
    return {
        "name": name, "description": description,
        "stream_name": stream, "stream_type": "metrics",
        "is_real_time": False, "enabled": True,
        "query_condition": {"type": "promql", "promql": promql, "sql": None,
                            "conditions": None, "aggregation": None,
                            "promql_condition": {"column": "value", "operator": ">=",
                                                 "value": value}},
        "trigger_condition": {"period": 5, "operator": ">=", "threshold": 1, "frequency": 1,
                              "frequency_type": "minutes", "silence": silence_min},
        "destinations": [DESTINATION],
    }


ALERTS = [
    sql_alert("pipeline_fallido",
              "Una ejecución del pipeline CI/CD (pruebas o despliegue) terminó en failure",
              "cicd_pipeline", "logs",
              "SELECT evento, commit, usuario, rama FROM \"cicd_pipeline\" "
              "WHERE resultado = 'failure'",
              period_min=60, silence_min=60),
    sql_alert("errores_5xx_aplicacion",
              "La aplicación respondió con statusCode >= 500",
              "default", "logs",
              "SELECT endpoint, statuscode, body FROM \"default\" WHERE statuscode >= 500",
              period_min=5),
    sql_alert("latencia_alta_aplicacion",
              "Peticiones con tiempo de respuesta mayor a 1000 ms",
              "default", "logs",
              "SELECT endpoint, duration_ms FROM \"default\" WHERE duration_ms > 1000",
              period_min=5, threshold=5),
    promql_alert("cpu_alta_ec2", "CPU de la instancia EC2 por encima del 80 %",
                 "system_cpu_utilization",
                 '(1 - avg(system_cpu_utilization{state="idle"})) * 100', 80),
    promql_alert("ram_alta_ec2", "Memoria RAM de la instancia EC2 por encima del 85 %",
                 "system_memory_utilization",
                 'avg(system_memory_utilization{state="used"}) * 100', 85),
]


def upsert(method_url_pairs, payload, label):
    for method, url in method_url_pairs:
        r = requests.request(method, url, json=payload, auth=AUTH, timeout=15)
        if r.ok:
            print(f"OK   {label}")
            return True
    print(f"FAIL {label}: {r.status_code} {r.text[:300]}")
    return False


def main():
    base = f"{URL}/api/{ORG}"
    ok = upsert([("POST", f"{base}/alerts/templates"),
                 ("PUT", f"{base}/alerts/templates/{TEMPLATE}")],
                {"name": TEMPLATE, "body": TEMPLATE_BODY, "type": "http", "title": ""},
                f"plantilla {TEMPLATE}")
    token = base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
    dest = {"name": DESTINATION, "type": "http", "method": "post",
            # URL pública: el guard SSRF de OpenObserve bloquea localhost/IPs privadas
            "url": f"{URL}/api/{ORG}/alertas_disparadas/_json",
            "skip_tls_verify": True, "template": TEMPLATE,
            "headers": {"Authorization": f"Basic {token}", "Content-Type": "application/json"}}
    ok &= upsert([("POST", f"{base}/alerts/destinations"),
                  ("PUT", f"{base}/alerts/destinations/{DESTINATION}")],
                 dest, f"destino {DESTINATION}")

    existing = requests.get(f"{URL}/api/v2/{ORG}/alerts", auth=AUTH, timeout=15).json()
    ids = {a["name"]: a.get("alert_id") or a.get("id") for a in existing.get("list", [])}
    for alert in ALERTS:
        if alert["name"] in ids:
            requests.delete(f"{URL}/api/v2/{ORG}/alerts/{ids[alert['name']]}", auth=AUTH,
                            timeout=15)
        ok &= upsert([("POST", f"{URL}/api/v2/{ORG}/alerts")], alert,
                     f"alerta {alert['name']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
