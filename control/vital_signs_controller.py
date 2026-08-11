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

        # V0.7 requirement already implemented by the original code:
        # apply a moving average filter over recent temperature readings.
        self.window = deque(
            maxlen=int(self.config.get("moving_average_window", 5))
        )

        # V0.7 requirement:
        # temperature trend detection using rate of change.
        # These variables store the previous filtered temperature and time
        # so that the rate of temperature change can be calculated.
        self.previous_avg = None
        self.previous_time = None

        # V0.7 requires detection of "rapid temperature increase",
        # but does not specify an exact numerical threshold.
        # Therefore this is a prototype implementation parameter
        # that can be reviewed/adjusted by the team.
        self.rapid_rise_threshold_c_per_min = 0.5

        mqtt_conf = self.config["mqtt"]
        self.client = MQTTClient(
            self.config["client_id"],
            mqtt_conf["broker"],
            mqtt_conf["port"],
            self.notify,
        )

    def register(self):
        self.registry.register({
            "registerType": "service",
            "id": self.config["client_id"],
            "type": "vital_signs_controller",
            "attribute": {
                "input": self.config["temperature_topic"],
                "outputs": [
                    self.config["summary_topic"],
                    self.config["alert_topic"],
                ],
            },
        })

    def start(self):
        self.register()
        self.client.start()
        self.client.subscribe(self.config["temperature_topic"])

    def notify(self, topic, payload):
        temp = float(payload["temperature_c"])

        # ------------------------------------------------------------
        # Existing V0.7 requirement:
        # moving average filter for reducing noise.
        # ------------------------------------------------------------
        self.window.append(temp)
        avg = round(sum(self.window) / len(self.window), 2)

        # Existing configurable fever threshold.
        threshold = float(
            self.config.get("fever_threshold_c", 38.0)
        )

        # ------------------------------------------------------------
        # Added for V0.7:
        # "Detects trends using rate of change
        #  (e.g., rapid increase in temperature over time)"
        #
        # Rate is calculated using the FILTERED temperature,
        # because the proposal first requires moving-average filtering
        # and then temperature trend analysis.
        #
        # Unit: degrees Celsius per minute.
        # ------------------------------------------------------------
        current_time = float(payload.get("timestamp", time.time()))
        rate_of_change = 0.0

        if (
            self.previous_avg is not None
            and self.previous_time is not None
        ):
            elapsed_seconds = current_time - self.previous_time

            if elapsed_seconds > 0:
                rate_of_change = (
                    (avg - self.previous_avg)
                    / elapsed_seconds
                    * 60.0
                )

        rate_of_change = round(rate_of_change, 2)

        # ------------------------------------------------------------
        # Added for V0.7:
        # detect "Rapid temperature increase".
        #
        # The proposal requires this function but does not define the
        # exact numerical rate threshold, therefore a prototype
        # threshold is used here.
        # ------------------------------------------------------------
        rapid_temperature_increase = (
            rate_of_change >= self.rapid_rise_threshold_c_per_min
        )

        # ------------------------------------------------------------
        # MQTT temperature summary.
        #
        # Existing fields are preserved.
        #
        # Added for V0.7:
        # temperature_rate_c_per_min
        # provides the required temperature trend information.
        # ------------------------------------------------------------
        self.client.publish(
            self.config["summary_topic"],
            {
                "patientId": payload.get("patientId"),
                "temperature_c": temp,
                "moving_average_c": avg,
                "temperature_rate_c_per_min": rate_of_change,
                "status": (
                    "fever"
                    if avg >= threshold
                    else "normal"
                ),
            },
        )

        # ------------------------------------------------------------
        # Existing V0.7 requirement:
        # fever detection and alert.
        # ------------------------------------------------------------
        if avg >= threshold:
            self.client.publish(
                self.config["alert_topic"],
                {
                    "patientId": payload.get("patientId"),
                    "severity": "high",
                    "kind": "temperature",
                    "message": (
                        f"Fever detected: moving average {avg} C"
                    ),
                },
            )

        # ------------------------------------------------------------
        # Added for V0.7:
        # /alerts/temperature must also support
        # "Rapid temperature increase".
        # ------------------------------------------------------------
        if rapid_temperature_increase:
            self.client.publish(
                self.config["alert_topic"],
                {
                    "patientId": payload.get("patientId"),
                    "severity": "high",
                    "kind": "temperature",
                    "message": (
                        "Rapid temperature increase: "
                        f"{rate_of_change} C/min"
                    ),
                },
            )

        # Save the current filtered value for the next rate calculation.
        self.previous_avg = avg
        self.previous_time = current_time


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--config",
        default="configs/controllers.json",
    )
    args = parser.parse_args()

    controller = VitalSignsController(args.config)
    controller.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        controller.client.stop()
