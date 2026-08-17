import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer # server side
from pathlib import Path
from typing import Dict, List
from urllib.parse import parse_qs, urlparse

from common.config import load_json

class CatalogState: # server status, receiving new registration
    def __init__(self, setting: Dict):
        self.setting = setting
        self.devices: List[Dict] = []   # device catalog
        self.services: List[Dict] = []  # service catalog

    def register(self, item: Dict) -> Dict:
        kind = item.get("registerType")
        if kind not in {"device", "service"}:
            return {
                "status": "fail", 
                "errorType": "registerType must be device or service", 
                "setting": ""}
        if not item.get("id") or not item.get("type"):
            return {
                "status": "fail", 
                "errorType": "missing id or type", 
                "setting": ""}
        
        target = self.devices if kind == "device" else self.services

        for index, existing in enumerate(target):
            if existing.get("id") == item["id"]:    # update
                target[index] = item
                return {
                    "status": "success", 
                    "errorType": "None", 
                    "setting": self.setting, 
                    "updated": True}
            
        target.append(item) # append new item
        return {
            "status": "success", 
            "errorType": "None", 
            "setting": self.setting}

    def delete(self, kind: str, object_id: str) -> Dict:
        target = self.devices if kind == "device" else self.services
        before = len(target)
        target[:] = [item for item in target if item.get("id") != object_id] # edit the quote can also edit the original list
        return {
            "status": "success", 
            "deleted": before - len(target)}

    def list_items(self, kind: str, item_type: str = None) -> Dict:
        target = self.devices if kind == "devices" else self.services
        data = [item for item in target if item_type is None or item.get("type") == item_type]  # None -> list all
        return {
            "status": "success", 
            "data": data}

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
                self._send({
                    "status": "fail", 
                    "errorType": "not found"}, 404)
                return
            length = int(self.headers.get("Content-Length", "0"))   # HTTP header contains the length of body
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))   # read the body of the request and decode it to a string, then parse it as JSON
            except json.JSONDecodeError:    # invalid JSON expression
                self._send({
                    "status": "fail", 
                    "errorType": "invalid json"}, 400)
                return
            result = state.register(payload)
            self._send(result, 200 if result["status"] == "success" else 400)

        def do_GET(self):
            parts = [p for p in urlparse(self.path).path.split("/") if p]   # exsiting
            if parts == ["setting"]:
                self._send(state.setting)
            elif parts and parts[0] in {"devices", "services"}:
                self._send(state.list_items(parts[0], parts[1] if len(parts) > 1 else None)) # None -> list all items
            elif parts and parts[0] == "config" and len(parts) == 2:
                config_key = parts[1]
                if config_key in state.setting:
                    self._send({
                        "status": "success",
                        config_key: state.setting[config_key]
                    })
                else:
                    self._send({
                        "status": "fail", 
                        "errorType": f"config key '{config_key}' not found"}, 404)
            elif parts == ["health"]:
                self._send({"status": "ok"})
            else:
                self._send({
                    "status": "fail", 
                    "errorType": "not found"}, 404)

        def do_DELETE(self):
            parts = [p for p in urlparse(self.path).path.split("/") if p]
            if len(parts) == 2 and parts[0] in {"device", "service"}:
                self._send(state.delete(parts[0], parts[1]))
            else:
                self._send({
                    "status": "fail", 
                    "errorType": "not found"}, 404)

        def log_message(self, fmt, *args):
            print(f"[catalog] {self.address_string()} - {fmt % args}")  
            # obtain the address of the client that sent the request and print it with the log message 
            # self.client_address -> (host, port) tuple, 
            # self.address_string() -> host name or IP address of the client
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
