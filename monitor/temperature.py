"""Lee la temperatura del host desde /sys y la envía a OpenObserve (stream ec2_temperatura).

Nota: la mayoría de instancias EC2 virtualizadas NO exponen sensores térmicos.
En ese caso se envía un registro con disponible=false para dejarlo documentado
en el dashboard, en lugar de inventar valores.
"""
import glob
import os
import socket
import time
from datetime import datetime, timezone

import requests

SYS = os.getenv("HOST_SYS", "/host/sys")
O2_URL = os.getenv("O2_URL", "http://openobserve:5080").rstrip("/")
ORG = os.getenv("O2_ORG", "default")
AUTH = (os.getenv("O2_USER", ""), os.getenv("O2_PASSWORD", ""))
INTERVAL = int(os.getenv("INTERVAL_SECONDS", "15"))
STREAM = "ec2_temperatura"
HOST = socket.gethostname()


def _read(path: str) -> str | None:
    try:
        with open(path) as fh:
            return fh.read().strip()
    except OSError:
        return None


def read_temperatures() -> list[dict]:
    readings = []
    for zone in glob.glob(f"{SYS}/class/thermal/thermal_zone*"):
        raw = _read(f"{zone}/temp")
        if raw and raw.lstrip("-").isdigit():
            readings.append({
                "sensor": _read(f"{zone}/type") or os.path.basename(zone),
                "temperatura_c": int(raw) / 1000,
            })
    for hwmon in glob.glob(f"{SYS}/class/hwmon/hwmon*"):
        name = _read(f"{hwmon}/name") or os.path.basename(hwmon)
        for inp in glob.glob(f"{hwmon}/temp*_input"):
            raw = _read(inp)
            if raw and raw.lstrip("-").isdigit():
                label = _read(inp.replace("_input", "_label")) or os.path.basename(inp)
                readings.append({"sensor": f"{name}/{label}", "temperatura_c": int(raw) / 1000})
    return readings


def main() -> None:
    warned = False
    while True:
        now = datetime.now(timezone.utc).isoformat()
        readings = read_temperatures()
        if readings:
            records = [{**r, "host": HOST, "disponible": True, "timestamp": now} for r in readings]
        else:
            records = [{"host": HOST, "disponible": False, "sensor": "ninguno", "timestamp": now}]
            if not warned:
                print("Aviso: el host no expone sensores de temperatura en /sys", flush=True)
                warned = True
        try:
            requests.post(f"{O2_URL}/api/{ORG}/{STREAM}/_json", json=records, auth=AUTH, timeout=10)
        except requests.RequestException as exc:
            print(f"No se pudo enviar a OpenObserve: {exc}", flush=True)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
