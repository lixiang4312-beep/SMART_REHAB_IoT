import argparse
import time
from collections import deque

from common.config import load_json
from common.mqtt_client import MQTTClient
from common.registry import RegistryClient


class VitalSignsController:
    def __init__(self, config_path: str):
        self.config = load_json(config_path)
        self.registry = RegistryClient(self.config["catalog_url"])
        self.window = deque(maxlen=int(self.config.get("moving_average_window", 5)))
        mqtt_conf = self.config["mqtt"]
        self.client = MQTTClient(self.config["client_id"], mqtt_conf["broker"], mqtt_conf["port"], self.notify)

    def register(self):
        self.registry.register({
            "registerType": "service",
            "id": self.config["client_id"],
            "type": "vital_signs_controller",
            "attribute": {"input": self.config["temperature_topic"], "outputs": [self.config["temperature_alert_topic"], self.config["summary_topic"]]},
        })

    def start(self):
        self.register()
        self.client.start()
        self.client.subscribe(self.config["temperature_topic"])

    def notify(self, topic, payload):
        temp = float(payload["temperature_c"])
        previous = self.window[-1] if self.window else None
        self.window.append(temp)
        avg = round(sum(self.window) / len(self.window), 2)
        threshold = float(self.config.get("fever_threshold_c", 38.0))
        rapid_rise = previous is not None and temp - previous >= float(self.config.get("temperature_rapid_rise_c", 1.0))
        status = "fever" if avg >= threshold else "rapid_rise" if rapid_rise else "normal"
        self.client.publish(self.config["summary_topic"], {
            "patientId": payload.get("patientId"),
            "temperature_c": temp,
            "moving_average_c": avg,
            "temperature_delta_c": round(temp - previous, 2) if previous is not None else 0,
            "status": status,
        })
        if avg >= threshold:
            self.client.publish(self.config["temperature_alert_topic"], {
                "patientId": payload.get("patientId"),
                "severity": "high",
                "kind": "temperature",
                "message": f"Fever detected: moving average {avg} C",
            })
        elif rapid_rise:
            self.client.publish(self.config["temperature_alert_topic"], {
                "patientId": payload.get("patientId"),
                "severity": "medium",
                "kind": "temperature",
                "message": f"Rapid temperature increase detected: {round(temp - previous, 2)} C",
            })


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/controllers.json")
    args = parser.parse_args()
    service = VitalSignsController(args.config)
    service.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        service.client.stop()
