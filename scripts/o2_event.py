"""Envía un evento del pipeline CI/CD a OpenObserve (stream cicd_pipeline) vía HTTP/JSON.

Uso: python scripts/o2_event.py <evento> <resultado> [detalle]
  evento:    pruebas | despliegue
  resultado: success | failure | cancelled | skipped
Variables: O2_URL, O2_USER, O2_PASSWORD, O2_ORG y las GITHUB_* del runner.
Si O2_URL no está definida, no hace nada (no rompe el pipeline).
"""
import json
import os
import sys
import urllib.request
from base64 import b64encode
from datetime import datetime, timezone


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    evento, resultado = sys.argv[1], sys.argv[2]
    detalle = sys.argv[3] if len(sys.argv) > 3 else ""

    url = os.getenv("O2_URL", "").rstrip("/")
    if not url:
        print("O2_URL no definida: se omite el registro en OpenObserve")
        return 0

    server = os.getenv("GITHUB_SERVER_URL", "https://github.com")
    repo = os.getenv("GITHUB_REPOSITORY", "")
    run_id = os.getenv("GITHUB_RUN_ID", "")
    record = {
        "evento": evento,
        "resultado": resultado,
        "exito": resultado == "success",
        "detalle": detalle,
        "commit": os.getenv("GITHUB_SHA", ""),
        "rama": os.getenv("GITHUB_REF_NAME", ""),
        "usuario": os.getenv("GITHUB_ACTOR", ""),
        "repositorio": repo,
        "workflow": os.getenv("GITHUB_WORKFLOW", ""),
        "run_id": run_id,
        "run_url": f"{server}/{repo}/actions/runs/{run_id}" if repo and run_id else "",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    org = os.getenv("O2_ORG", "default")
    token = b64encode(f"{os.getenv('O2_USER', '')}:{os.getenv('O2_PASSWORD', '')}".encode()).decode()
    req = urllib.request.Request(
        f"{url}/api/{org}/cicd_pipeline/_json",
        data=json.dumps([record]).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Basic {token}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            print(f"Evento '{evento}={resultado}' registrado en OpenObserve (HTTP {resp.status})")
    except Exception as exc:  # noqa: BLE001
        print(f"Advertencia: no se pudo registrar en OpenObserve: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
