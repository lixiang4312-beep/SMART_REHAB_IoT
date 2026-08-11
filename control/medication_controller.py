import argparse
import threading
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

        # Local configuration is kept as a fallback.
        # The actual schedule is updated from System Catalog at startup.
        self.medication_schedule = list(
            self.config.get(
                "medication_schedule",
                ["08:00", "20:00"],
            )
        )

        self.patient_id = "default_patient"

        # V0.7 adherence tracking.
        self.adherence_stats = {
            "total_taken": 0,
            "total_missed": 0,
        }

        # Prevent duplicate evaluation of the same medication slot.
        self.evaluated_schedules = set()

        mqtt_conf = self.config["mqtt"]
        self.client = MQTTClient(
            "medication_controller",
            mqtt_conf["broker"],
            mqtt_conf["port"],
            self.notify,
        )

    def register(self):
        self.registry.register({
            "registerType": "service",
            "id": "medication_controller",
            "type": "medication_controller",
            "attribute": {
                "input": self.config["pillbox_topic"],
                "outputs": [
                    self.config["medication_alert_topic"],
                    self.config["medication_summary_topic"],
                ],
            },
        })

    def load_catalog_settings(self):
        """Retrieve medication schedule and patient ID from System Catalog."""
        setting = self.registry.get_setting()

        schedule = setting.get("medication_schedule")

        if isinstance(schedule, list) and schedule:
            self.medication_schedule = schedule

        self.patient_id = setting.get(
            "patientId",
            self.patient_id,
        )

    def start(self):
        self.register()
        self.load_catalog_settings()

        self.client.start()
        self.client.subscribe(
            self.config["pillbox_topic"]
        )

        # Periodically check whether scheduled medication
        # has been missed.
        self.check_thread = threading.Thread(
            target=self._check_missed_loop,
            daemon=True,
        )
        self.check_thread.start()

    def _check_missed_loop(self):
        while True:
            self.check_missed()
            time.sleep(10)

    def check_missed(self, current_time=None):
        """
        Detect a missed medication when no pillbox-open event
        has been associated with a schedule before its allowed
        delay window expires.
        """
        now = current_time or datetime.now()

        allowed = int(
            self.config.get(
                "medication_allowed_delay_min",
                30,
            )
        )

        for scheduled in self.medication_schedule:
            hour, minute = [
                int(x)
                for x in scheduled.split(":")
            ]

            scheduled_time = now.replace(
                hour=hour,
                minute=minute,
                second=0,
                microsecond=0,
            )

            schedule_id = scheduled_time.strftime(
                "%Y-%m-%d %H:%M"
            )

            if schedule_id in self.evaluated_schedules:
                continue

            if (
                now
                > scheduled_time
                + timedelta(minutes=allowed)
            ):
                self.evaluated_schedules.add(
                    schedule_id
                )

                self.adherence_stats[
                    "total_missed"
                ] += 1

                self.client.publish(
                    self.config[
                        "medication_alert_topic"
                    ],
                    {
                        "patientId": self.patient_id,
                        "severity": "high",
                        "kind": "medication",
                        "message": (
                            "Missed medication for "
                            f"schedule {scheduled}"
                        ),
                    },
                )

                self._publish_summary(
                    patient_id=self.patient_id,
                    event="missed_check",
                    status="missed",
                    nearest=scheduled,
                )

    def _publish_summary(
        self,
        patient_id,
        event,
        status,
        nearest,
    ):
        total = (
            self.adherence_stats["total_taken"]
            + self.adherence_stats["total_missed"]
        )

        if total > 0:
            adherence_rate = round(
                (
                    self.adherence_stats["total_taken"]
                    / total
                    * 100
                ),
                1,
            )
        else:
            adherence_rate = 100.0

        self.client.publish(
            self.config["medication_summary_topic"],
            {
                "patientId": patient_id,
                "event": event,
                "status": status,
                "nearest_schedule": nearest,
                "total_taken": (
                    self.adherence_stats["total_taken"]
                ),
                "total_missed": (
                    self.adherence_stats["total_missed"]
                ),
                "adherence_rate_percent": (
                    adherence_rate
                ),
            },
        )

    def notify(self, topic, payload):
        if payload.get("event") != "open":
            return

        now = datetime.fromtimestamp(
            payload.get(
                "timestamp",
                time.time(),
            )
        )

        self.events.append(now)

        status, scheduled = self.classify(now)

        # Mark this schedule slot as taken so that the
        # background missed-check does not flag it later.
        if (
            status != "unscheduled"
            and scheduled
        ):
            hour, minute = [
                int(x)
                for x in scheduled.split(":")
            ]

            scheduled_time = now.replace(
                hour=hour,
                minute=minute,
                second=0,
                microsecond=0,
            )

            schedule_id = scheduled_time.strftime(
                "%Y-%m-%d %H:%M"
            )

            if (
                schedule_id
                not in self.evaluated_schedules
            ):
                self.evaluated_schedules.add(
                    schedule_id
                )

                self.adherence_stats[
                    "total_taken"
                ] += 1

        if status == "delayed":
            self.client.publish(
                self.config[
                    "medication_alert_topic"
                ],
                {
                    "patientId": payload.get(
                        "patientId",
                        self.patient_id,
                    ),
                    "severity": "medium",
                    "kind": "medication",
                    "message": (
                        "Medication taken late for "
                        f"schedule {scheduled}"
                    ),
                },
            )

        self._publish_summary(
            patient_id=payload.get(
                "patientId",
                self.patient_id,
            ),
            event="pillbox_open",
            status=status,
            nearest=scheduled,
        )

    def classify(self, actual_time):
        allowed = int(
            self.config.get(
                "medication_allowed_delay_min",
                30,
            )
        )

        best = None
        best_delta = None

        for scheduled in self.medication_schedule:
            hour, minute = [
                int(x)
                for x in scheduled.split(":")
            ]

            scheduled_time = actual_time.replace(
                hour=hour,
                minute=minute,
                second=0,
                microsecond=0,
            )

            delta_min = abs(
                (
                    actual_time
                    - scheduled_time
                ).total_seconds()
            ) / 60

            if (
                best_delta is None
                or delta_min < best_delta
            ):
                best = scheduled
                best_delta = delta_min

        if best_delta is None:
            return "unscheduled", ""

        return (
            "on_time"
            if best_delta <= allowed
            else "delayed",
            best,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--config",
        default="configs/controllers.json",
    )

    args = parser.parse_args()

    service = MedicationController(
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