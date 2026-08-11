import argparse
import json
import time
import urllib.request
from collections import deque
from datetime import datetime, timedelta
from urllib.parse import urlencode

from common.config import load_json
from common.mqtt_client import MQTTClient
from common.registry import RegistryClient


class SleepController:
    def __init__(self, config_path: str):
        self.config = load_json(config_path)
        self.registry = RegistryClient(self.config["catalog_url"])

        # Preserve A's real-time buffering logic.
        self.window = deque()
        self.last_summary = 0

        mqtt_conf = self.config["mqtt"]
        self.client = MQTTClient(
            "sleep_controller",
            mqtt_conf["broker"],
            mqtt_conf["port"],
            self.notify,
        )

        # Local fallback values.
        # These are updated from System Catalog / historical data
        # when platform services are available.
        self.night_schedule = {
            "start": "22:00",
            "end": "07:00",
        }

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
        """
        Retrieve sleep window and awakening threshold
        from System Catalog.
        """
        setting = self.registry.get_setting()

        # Preserve A's original sleep_window configuration.
        # Use Gemini's night_sleep_window only as fallback.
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

    def _get_adapter_url(self):
        """
        Discover ThingSpeak Adapter through System Catalog.
        """
        services = self.registry.get_services(
            "thingspeak_adapter"
        )

        service_list = services.get("data", [])

        if not service_list:
            return ""

        return (
            service_list[0]
            .get("attribute", {})
            .get("rest", "")
            .rstrip("/")
        )

    def _fetch_series(self, topic, limit=200):
        """
        Retrieve historical time-series data from
        ThingSpeak Adapter REST /series.
        """
        adapter_url = self._get_adapter_url()

        if not adapter_url:
            return []

        query = urlencode({
            "topic": topic,
            "limit": limit,
        })

        url = f"{adapter_url}/series?{query}"

        with urllib.request.urlopen(
            url,
            timeout=5,
        ) as response:
            result = json.loads(
                response.read().decode("utf-8")
            )

        return result.get("data", [])

    def _fetch_historical_sleep_baseline(self):
        """
        Calculate historical sleep baseline from
        previously stored sleep summaries.
        """
        rows = self._fetch_series(
            self.config["sleep_summary_topic"],
            limit=50,
        )

        scores = []

        for row in rows:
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

    @staticmethod
    def _parse_schedule_time(value):
        """
        Convert schedule values such as:
        '22:00', '07:30', 22
        into hour/minute integers.
        """
        if isinstance(value, (int, float)):
            return int(value), 0

        text = str(value)

        if ":" in text:
            hour, minute = text.split(":", 1)
            return int(hour), int(minute)

        return int(text), 0

    def _latest_completed_sleep_window(
        self,
        reference_timestamp,
    ):
        """
        Determine the most recent sleep window that has
        completely finished before reference_timestamp.
        """
        reference = datetime.fromtimestamp(
            reference_timestamp
        )

        start_hour, start_minute = (
            self._parse_schedule_time(
                self.night_schedule["start"]
            )
        )

        end_hour, end_minute = (
            self._parse_schedule_time(
                self.night_schedule["end"]
            )
        )

        end_candidate = reference.replace(
            hour=end_hour,
            minute=end_minute,
            second=0,
            microsecond=0,
        )

        # If today's sleep end has not happened yet,
        # the latest completed session ended yesterday.
        if reference < end_candidate:
            session_end = (
                end_candidate
                - timedelta(days=1)
            )
        else:
            session_end = end_candidate

        start_minutes = (
            start_hour * 60
            + start_minute
        )

        end_minutes = (
            end_hour * 60
            + end_minute
        )

        if start_minutes > end_minutes:
            # Overnight schedule, e.g. 22:00 -> 07:00.
            duration_minutes = (
                24 * 60
                - start_minutes
                + end_minutes
            )

            session_start = (
                session_end
                - timedelta(
                    minutes=duration_minutes
                )
            )

        else:
            # Same-day schedule.
            session_start = session_end.replace(
                hour=start_hour,
                minute=start_minute,
                second=0,
                microsecond=0,
            )

        return (
            session_start.timestamp(),
            session_end.timestamp(),
        )

    def _fetch_completed_night_activity(
        self,
        reference_timestamp,
    ):
        """
        Retrieve raw night activity and keep only data
        belonging to the most recent completed sleep period.
        """
        rows = self._fetch_series(
            self.config["night_activity_topic"],
            limit=5000,
        )

        start_ts, end_ts = (
            self._latest_completed_sleep_window(
                reference_timestamp
            )
        )

        session = []

        for row in rows:
            payload = row.get("payload", {})

            timestamp = row.get(
                "timestamp",
                payload.get("timestamp"),
            )

            if timestamp is None:
                continue

            timestamp = float(timestamp)

            if (
                start_ts
                <= timestamp
                <= end_ts
            ):
                motion = int(
                    payload.get(
                        "motion_count",
                        0,
                    )
                )

                session.append(
                    (timestamp, motion)
                )

        session.sort(
            key=lambda item: item[0]
        )

        return session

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
        # Preserve sensor measurement time whenever available.
        now = float(
            payload.get(
                "timestamp",
                time.time(),
            )
        )

        motion = int(
            payload.get(
                "motion_count",
                0,
            )
        )

        # A's original real-time buffer remains available.
        self.window.append(
            (now, motion)
        )

        cutoff = (
            now
            - int(
                self.config.get(
                    "sleep_window_sec",
                    300,
                )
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

        if (
            now - self.last_summary
            < interval
        ):
            return

        self.last_summary = now

        # Proposal V0.7:
        # prefer the latest completed full-night history
        # from ThingSpeak Adapter.
        analysis_window = []

        try:
            analysis_window = (
                self._fetch_completed_night_activity(
                    now
                )
            )
        except Exception as exc:
            print(
                "Full-night history unavailable, "
                f"using real-time buffer: {exc}"
            )

        # If no completed historical session exists yet,
        # preserve A's original real-time behaviour.
        if len(analysis_window) < 2:
            analysis_window = list(
                self.window
            )
            data_source = "realtime_buffer"

        else:
            data_source = (
                "historical_completed_session"
            )

        movements = [
            value
            for _, value in analysis_window
        ]

        if not movements:
            return

        # Sleep duration based on the selected analysis data.
        if len(analysis_window) >= 2:
            sleep_duration_sec = (
                analysis_window[-1][0]
                - analysis_window[0][0]
            )
        else:
            sleep_duration_sec = 0

        sleep_duration_hours = round(
            sleep_duration_sec / 3600.0,
            4,
        )

        # Adaptive awakening threshold.
        if (
            self.historical_baseline_score
            < 75.0
        ):
            adaptive_threshold = max(
                4,
                self.awakening_motion_threshold
                - 2,
            )
        else:
            adaptive_threshold = (
                self.awakening_motion_threshold
            )

        # Number of awakenings / restless events.
        restlessness = sum(
            1
            for value in movements
            if value >= adaptive_threshold
        )

        # Statistical aggregation.
        mean_motion = (
            sum(movements)
            / len(movements)
        )

        variance_motion = (
            sum(
                (value - mean_motion) ** 2
                for value in movements
            )
            / len(movements)
        )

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

        # Compare against historical baseline.
        baseline_deviation = round(
            score
            - self.historical_baseline_score,
            1,
        )

        start_text = (
            self._format_schedule_value(
                self.night_schedule["start"]
            )
        )

        end_text = (
            self._format_schedule_value(
                self.night_schedule["end"]
            )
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
                "analysis_source": data_source,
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