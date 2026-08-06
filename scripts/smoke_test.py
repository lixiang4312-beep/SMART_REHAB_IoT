import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable


def request_json(url, method="GET", payload=None, timeout=3):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def wait_for(url, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            result = request_json(url, timeout=1)
            if result.get("status") == "ok":
                return True
        except (urllib.error.URLError, TimeoutError):
            time.sleep(0.2)
    return False


def main():
    catalog = subprocess.Popen(
        [PYTHON, "-m", "catalog.system_catalog", "--config", "configs/catalog.json"],
        cwd=ROOT,
    )
    try:
        assert wait_for("http://127.0.0.1:8090/health"), "catalog did not start"
        payload = {
            "registerType": "device",
            "id": "smoke_temperature",
            "type": "temperature",
            "topic": "/smoke/temperature",
            "attribute": {"unit": "C"},
        }
        request_json("http://127.0.0.1:8090/register", method="POST", payload=payload)
        devices = request_json("http://127.0.0.1:8090/devices/temperature")
        assert devices["data"][0]["id"] == "smoke_temperature"
        print("smoke test passed")
    finally:
        catalog.terminate()
        catalog.wait(timeout=5)


if __name__ == "__main__":
    main()
