import argparse
import json
import time
import urllib.request
from collections import deque
from urllib.parse import urlencode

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
        self.client = MQTTClient(
            "sleep_controller",
            mqtt_conf["broker"],
            mqtt_conf["port"],
            self.notify,
        )

        # Local values are fallbacks. They are updated from external
        # services at startup when those services are available.
        self.night_schedule = {"start": "22:00", "end": "07:00"}

        self.historical_baseline_score = float(
            self.config.get(
                "historical_sleep_baseline_score",
                85.0,
            )
        )

        self.awakening_motion_threshold = int(
            self.config.get(
                "awakening_motion_threshold",
                8,
            )
        )

    def register(self):
        self.registry.register({
            "registerType": "service",
            "id": "sleep_controller",
            "type": "sleep_controller",
            "attribute": {
                "input": self.config["night_activity_topic"],
                "outputs": [
                    self.config["sleep_summary_topic"],
                ],
            },
        })

    def _load_catalog_sleep_settings(self):
        setting = self.registry.get_setting()

        # A's Catalog already contains sleep_window.
        # Fall back to Gemini's V0.7 night_sleep_window if needed.
        schedule = setting.get("sleep_window")

        if not isinstance(schedule, dict):
            schedule = setting.get("night_sleep_window")

        if isinstance(schedule, dict):
            self.night_schedule = {
                "start": schedule.get(
                    "start",
                    self.night_schedule["start"],
                ),
                "end": schedule.get(
                    "end",
                    self.night_schedule["end"],
                ),
            }

        thresholds = setting.get("thresholds", {})

        self.awakening_motion_threshold = int(
            thresholds.get(
                "awakening_motion_threshold",
                thresholds.get(
                    "awakening_motion_base",
                    self.awakening_motion_threshold,
                ),
            )
        )

    def _fetch_historical_sleep_baseline(self):
        services = self.registry.get_services(
            "thingspeak_adapter"
        )
        service_list = services.get("data", [])

        if not service_list:
            return

        adapter_url = (
            service_list[0]
            .get("attribute", {})
            .get("rest", "")
            .rstrip("/")
        )

        if not adapter_url:
            return

        query = urlencode({
            "topic": self.config["sleep_summary_topic"],
            "limit": 50,
        })

        url = f"{adapter_url}/series?{query}"

        with urllib.request.urlopen(
            url,
            timeout=5,
        ) as response:
            result = json.loads(
                response.read().decode("utf-8")
            )

        scores = []

        for row in result.get("data", []):
            payload = row.get("payload", {})
            score = payload.get(
                "sleep_quality_score"
            )

            if score is not None:
                scores.append(float(score))

        if scores:
            self.historical_baseline_score = (
                sum(scores) / len(scores)
            )

    def start(self):
        self.register()

        try:
            self._load_catalog_sleep_settings()
        except Exception as exc:
            print(
                "Catalog sleep settings unavailable, "
                f"keeping defaults: {exc}"
            )

        try:
            self._fetch_historical_sleep_baseline()
        except Exception as exc:
            print(
                "Historical sleep baseline unavailable, "
                f"keeping fallback: {exc}"
            )

        self.client.start()
        self.client.subscribe(
            self.config["night_activity_topic"]
        )

    @staticmethod
    def _format_schedule_value(value):
        if isinstance(value, (int, float)):
            return f"{int(value):02d}:00"

        text = str(value)

        if ":" not in text and text.isdigit():
            return f"{int(text):02d}:00"

        return text

    def notify(self, topic, payload):
        # Use sensor measurement time when available.
        now = float(
            payload.get("timestamp", time.time())
        )

        motion = int(
            payload.get("motion_count", 0)
        )

        self.window.append((now, motion))

        cutoff = now - int(
            self.config.get(
                "sleep_window_sec",
                300,
            )
        )

        while (
            self.window
            and self.window[0][0] < cutoff
        ):
            self.window.popleft()

        interval = int(
            self.config.get(
                "sleep_summary_interval_sec",
                60,
            )
        )

        if now - self.last_summary < interval:
            return

        self.last_summary = now

        movements = [
            value
            for _, value in self.window
        ]

        if not movements:
            return

        # 1. Sleep duration within the prototype analysis window.
        sleep_duration_sec = (
            self.window[-1][0]
            - self.window[0][0]
        )

        sleep_duration_hours = round(
            sleep_duration_sec / 3600.0,
            4,
        )

        # 2. Adaptive awakening threshold.
        if self.historical_baseline_score < 75.0:
            adaptive_threshold = max(
                4,
                self.awakening_motion_threshold - 2,
            )
        else:
            adaptive_threshold = (
                self.awakening_motion_threshold
            )

        restlessness = sum(
            1
            for value in movements
            if value >= adaptive_threshold
        )

        # 3. Statistical aggregation.
        mean_motion = (
            sum(movements) / len(movements)
        )

        variance_motion = sum(
            (value - mean_motion) ** 2
            for value in movements
        ) / len(movements)

        avg_motion = round(
            mean_motion,
            2,
        )

        var_motion = round(
            variance_motion,
            2,
        )

        # Preserve A's original sleep-quality score logic.
        score = max(
            0,
            min(
                100,
                100
                - restlessness * 12
                - avg_motion * 2,
            ),
        )

        # 4. Historical baseline comparison.
        baseline_deviation = round(
            score
            - self.historical_baseline_score,
            1,
        )

        start_text = self._format_schedule_value(
            self.night_schedule["start"]
        )

        end_text = self._format_schedule_value(
            self.night_schedule["end"]
        )

        self.client.publish(
            self.config["sleep_summary_topic"],
            {
                "patientId": payload.get(
                    "patientId"
                ),
                "sleep_quality_score": round(
                    score,
                    1,
                ),
                "restlessness_events": (
                    restlessness
                ),
                "average_motion": avg_motion,
                "variance_motion": var_motion,
                "sleep_duration_hours": (
                    sleep_duration_hours
                ),
                "historical_baseline_deviation": (
                    baseline_deviation
                ),
                "night_schedule_applied": (
                    f"{start_text}-{end_text}"
                ),
            },
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--config",
        default="configs/controllers.json",
    )

    args = parser.parse_args()

    service = SleepController(
        args.config
    )

    service.start()

    try:
        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        pass

    finally:
        service.client.stop()