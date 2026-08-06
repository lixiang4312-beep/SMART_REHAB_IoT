import argparse
import time

from common.config import load_json
from common.mqtt_client import MQTTClient
from common.registry import RegistryClient


class ReminderScheduler:
    def __init__(self, config_path: str):
        self.config = load_json(config_path)
        self.registry = RegistryClient(self.config["catalog_url"])
        mqtt_conf = self.config["mqtt"]
        self.client = MQTTClient("reminder_scheduler", mqtt_conf["broker"], mqtt_conf["port"], self.notify)

    def register(self):
        self.registry.register({
            "registerType": "service",
            "id": "reminder_scheduler",
            "type": "reminder_scheduler",
            "attribute": {"inputs": self.config["alert_topics"], "output": self.config["notification_topic"]},
        })

    def start(self):
        self.register()
        self.client.start()
        self.client.subscribe_many(self.config["alert_topics"])

    def notify(self, topic, payload):
        priority = {"high": 1, "medium": 2, "low": 3}.get(payload.get("severity"), 3)
        self.client.publish(self.config["notification_topic"], {
            "patientId": payload.get("patientId"),
            "priority": priority,
            "source_topic": topic,
            "message": payload.get("message", "New rehabilitation reminder"),
        })


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/controllers.json")
    args = parser.parse_args()
    service = ReminderScheduler(args.config)
    service.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        service.client.stop()
