import argparse
import time
from collections import deque

from common.config import load_json
from common.mqtt_client import MQTTClient
from common.registry import RegistryClient


class SleepController:
    def __init__(self, config_path: str):
        self.config = load_json(config_path)
        self.registry = RegistryClient(self.config["catalog_url"])
        self.window = deque()
        self.last_summary = 0
        mqtt_conf = self.config["mqtt"]
        self.client = MQTTClient("sleep_controller", mqtt_conf["broker"], mqtt_conf["port"], self.notify)

    def register(self):
        self.registry.register({
            "registerType": "service",
            "id": "sleep_controller",
            "type": "sleep_controller",
            "attribute": {"input": self.config["night_activity_topic"], "outputs": [self.config["sleep_summary_topic"]]},
        })

    def start(self):
        self.register()
        self.client.start()
        self.client.subscribe(self.config["night_activity_topic"])

    def notify(self, topic, payload):
        now = time.time()
        motion = int(payload.get("motion_count", 0))
        self.window.append((now, motion))
        cutoff = now - int(self.config.get("sleep_window_sec", 300))
        while self.window and self.window[0][0] < cutoff:
            self.window.popleft()
        interval = int(self.config.get("sleep_summary_interval_sec", 60))
        if now - self.last_summary < interval:
            return
        self.last_summary = now
        movements = [value for _, value in self.window]
        restlessness = sum(1 for value in movements if value >= int(self.config.get("awakening_motion_threshold", 8)))
        avg_motion = round(sum(movements) / len(movements), 2) if movements else 0
        score = max(0, min(100, 100 - restlessness * 12 - avg_motion * 2))
        self.client.publish(self.config["sleep_summary_topic"], {
            "patientId": payload.get("patientId"),
            "sleep_quality_score": round(score, 1),
            "restlessness_events": restlessness,
            "average_motion": avg_motion,
        })


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/controllers.json")
    args = parser.parse_args()
    service = SleepController(args.config)
    service.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        service.client.stop()
