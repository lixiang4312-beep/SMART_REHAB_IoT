import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, List
from urllib.parse import parse_qs, urlparse

from common.config import load_json


class CatalogState:
    def __init__(self, setting: Dict):
        self.setting = setting
        self.devices: List[Dict] = []
        self.services: List[Dict] = []
        
        # ==========================================
        # V0.7 IMPLEMENTATION: Centralized Configuration Storage
        # Ensuring all required schedules, thresholds, and settings are available
        # ==========================================
        v07_required_configs = {
            "thresholds": {
                "rapid_rise_c_per_min": 0.5,
                "inactivity_motion_base": 20,
                "awakening_motion_base": 8
            },
            "medication_schedule": ["08:00", "13:00", "20:00"],
            "night_sleep_window": {"start": 22, "end": 6},
            "target_activity_level": "Medium",
            "time_based_schedules": [
                {"time": "08:00", "type": "medication", "message": "Take your medication at 08:00", "priority": 1},
                {"time": "20:00", "type": "medication", "message": "Take your medication at 20:00", "priority": 1},
                {"time": "10:00", "type": "activity", "message": "Morning stretch reminder", "priority": 3}
            ],
            "notification_settings": {
                "language": "en",
                "telegram_alerts_enabled": True
            }
        }
        
        # Merge V0.7 configs into the main setting dictionary if not explicitly provided in json
        for key, value in v07_required_configs.items():
    	    if key not in self.setting:
        	    self.setting[key] = value
    	    elif isinstance(value, dict) and isinstance(self.setting[key], dict):
        	    for sub_key, sub_value in value.items():
            		    self.setting[key].setdefault(sub_key, sub_value)

    def register(self, item: Dict) -> Dict:
        kind = item.get("registerType")
        if kind not in {"device", "service"}:
            return {"status": "fail", "errorType": "registerType must be device or service", "setting": ""}
        if not item.get("id") or not item.get("type"):
            return {"status": "fail", "errorType": "missing id or type", "setting": ""}
        target = self.devices if kind == "device" else self.services
        if any(existing.get("id") == item["id"] for existing in target):
            return {"status": "fail", "errorType": "id already exists", "setting": ""}
        target.append(item)
        return {"status": "success", "errorType": "None", "setting": self.setting}

    def delete(self, kind: str, object_id: str) -> Dict:
        target = self.devices if kind == "device" else self.services
        before = len(target)
        target[:] = [item for item in target if item.get("id") != object_id]
        return {"status": "success", "deleted": before - len(target)}

    def list_items(self, kind: str, item_type: str = None) -> Dict:
        target = self.devices if kind == "devices" else self.services
        data = [item for item in target if item_type is None or item.get("type") == item_type]
        return {"status": "success", "data": data}


def make_handler(state: CatalogState):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, payload: Dict, code: int = 200):
            data = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            parsed = urlparse(self.path)
            if parsed.path not in {"/", "/register"}:
                self._send({"status": "fail", "errorType": "not found"}, 404)
                return
            length = int(self.headers.get("Content-Length", "0"))
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except json.JSONDecodeError:
                self._send({"status": "fail", "errorType": "invalid json"}, 400)
                return
            result = state.register(payload)
            self._send(result, 200 if result["status"] == "success" else 400)

        def do_GET(self):
            parts = [p for p in urlparse(self.path).path.split("/") if p]
            
            if parts == ["setting"]:
                self._send(state.setting)
                
            # ==========================================
            # V0.7 IMPLEMENTATION: REST endpoints for specific configurations
            # E.g., GET /config/medication_schedule
            # ==========================================
            elif len(parts) == 2 and parts[0] == "config":
                config_key = parts[1]
                if config_key in state.setting:
                    self._send({"status": "success", "data": state.setting[config_key]})
                else:
                    self._send({"status": "fail", "errorType": f"Config key '{config_key}' not found"}, 404)
                    
            elif parts and parts[0] in {"devices", "services"}:
                self._send(state.list_items(parts[0], parts[1] if len(parts) > 1 else None))
            elif parts == ["health"]:
                self._send({"status": "ok"})
            else:
                self._send({"status": "fail", "errorType": "not found"}, 404)

        def do_DELETE(self):
            parts = [p for p in urlparse(self.path).path.split("/") if p]
            if len(parts) == 2 and parts[0] in {"device", "service"}:
                self._send(state.delete(parts[0], parts[1]))
            else:
                self._send({"status": "fail", "errorType": "not found"}, 404)

        def log_message(self, fmt, *args):
            print(f"[catalog] {self.address_string()} - {fmt % args}")

    return Handler


def run(config_path: str):
    config = load_json(config_path)
    state = CatalogState(config["setting"])
    host = config.get("host", "0.0.0.0")
    port = int(config.get("port", 8090))
    server = ThreadingHTTPServer((host, port), make_handler(state))
    print(f"[catalog] running at http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/catalog.json")
    args = parser.parse_args()
    run(args.config)
