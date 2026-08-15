import argparse
import time
from collections import deque

from common.config import load_json
from common.mqtt_client import MQTTClient
from common.registry import RegistryClient

# connector -> perodically publish simulated sensor data
# controller -> receive sensor data, publish abnormal alerts and summaries

class ActivityController:
    def __init__(self, config_path: str):
        self.config = load_json(config_path)
        self.registry = RegistryClient(self.config["catalog_url"])  # 
        self.window = deque()   # double-ended queue
        self.inactive_since = None
        mqtt_conf = self.config["mqtt"]
        self.client = MQTTClient("activity_controller", mqtt_conf["broker"], mqtt_conf["port"], self.notify)

    def register(self):
        self.registry.register({
            "registerType": "service",
            "id": "activity_controller",
            "type": "activity_controller",
            "attribute": {
                "input": self.config["activity_topic"], 
                "outputs": [self.config["activity_alert_topic"], 
                            self.config["activity_summary_topic"]]},
        })

    def start(self):
        self.register()
        self.client.start()
        self.client.subscribe(self.config["activity_topic"])

    def notify(self, topic, payload):
        now = time.time()
        self.window.append((now, int(payload.get("motion_count", 0))))
        cutoff = now - int(self.config.get("activity_window_sec", 60))
        while self.window and self.window[0][0] < cutoff:   # self.window avoid reaching empty deque
            self.window.popleft()
        total_motion = sum(value for _, value in self.window)
        threshold = int(self.config.get("inactivity_motion_threshold", 20))
        status = "inactive" if total_motion < threshold else "active"
        if status == "inactive":
            self.inactive_since = self.inactive_since or now    # None or now
        else:
            self.inactive_since = None
        self.client.publish(self.config["activity_summary_topic"], {
            "patientId": payload.get("patientId"),
            "window_sec": self.config.get("activity_window_sec", 60),
            "motion_total": total_motion,
            "status": status,
        })
        alert_after = int(self.config.get("inactivity_alert_after_sec", 120))
        if self.inactive_since and now - self.inactive_since >= alert_after:
            self.client.publish(self.config["activity_alert_topic"], {
                "patientId": payload.get("patientId"),
                "severity": "medium",
                "kind": "activity",
                "message": f"Prolonged inactivity detected for at least {alert_after} seconds",
            })
            self.inactive_since = now

        # long enough inactive time -> alert


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/controllers.json")
    args = parser.parse_args()
    service = ActivityController(args.config)
    service.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        service.client.stop()
