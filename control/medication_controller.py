import argparse
import time
from datetime import datetime, timedelta

from common.config import load_json
from common.mqtt_client import MQTTClient
from common.registry import RegistryClient


class MedicationController:
    def __init__(self, config_path: str):
        self.config = load_json(config_path)
        self.registry = RegistryClient(self.config["catalog_url"])
        self.events = []
        # Prevents repeated delayed alerts for the same patient/date/schedule dose.
        self.alerted_doses = set()
        mqtt_conf = self.config["mqtt"]
        self.client = MQTTClient("medication_controller", mqtt_conf["broker"], mqtt_conf["port"], self.notify)

    def register(self):
        self.registry.register({
            "registerType": "service",
            "id": "medication_controller",
            "type": "medication_controller",
            "attribute": {"input": self.config["pillbox_topic"], "outputs": [self.config["medication_alert_topic"], self.config["medication_summary_topic"]]},
        })

    def start(self):
        self.register()
        self.client.start()
        self.client.subscribe(self.config["pillbox_topic"])

    def notify(self, topic, payload):
        if payload.get("event") != "open":
            return
        now = datetime.fromtimestamp(payload.get("timestamp", time.time()))
        self.events.append(now)
        status, scheduled = self.classify(now)
        self.client.publish(self.config["medication_summary_topic"], {
            "patientId": payload.get("patientId"),
            "event": "pillbox_open",
            "status": status,
            "nearest_schedule": scheduled,
        })
        if status == "delayed":
            patient_id = payload.get("patientId")
            dose_key = (patient_id, now.date().isoformat(), scheduled)
            if dose_key not in self.alerted_doses:
                self.client.publish(self.config["medication_alert_topic"], {
                    "patientId": patient_id,
                    "severity": "medium",
                    "kind": "medication",
                    "message": f"Medication taken late for schedule {scheduled}",
                })
                self.alerted_doses.add(dose_key)

    def classify(self, actual_time):
        allowed = int(self.config.get("medication_allowed_delay_min", 30))
        best = None
        best_delta = None
        for scheduled in self.config.get("medication_schedule", []):
            hour, minute = [int(x) for x in scheduled.split(":")]
            scheduled_time = actual_time.replace(hour=hour, minute=minute, second=0, microsecond=0)
            delta_min = abs((actual_time - scheduled_time).total_seconds()) / 60
            if best_delta is None or delta_min < best_delta:
                best = scheduled
                best_delta = delta_min
        if best_delta is None:
            return "unscheduled", ""
        return ("on_time" if best_delta <= allowed else "delayed", best)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/controllers.json")
    args = parser.parse_args()
    service = MedicationController(args.config)
    service.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        service.client.stop()
