import argparse
import threading
import time
from datetime import datetime

from common.config import load_json
from common.mqtt_client import MQTTClient
from common.registry import RegistryClient


class ReminderScheduler:
    def __init__(self, config_path: str):
        self.config = load_json(config_path)
        self.registry = RegistryClient(self.config["catalog_url"])

        # Local fallback schedules.
        # These are replaced by System Catalog settings at startup.
        self.time_schedules = [
            {
                "time": "08:00",
                "type": "medication",
                "message": "Take your medication at 08:00",
                "priority": 1,
            },
            {
                "time": "20:00",
                "type": "medication",
                "message": "Take your medication at 20:00",
                "priority": 1,
            },
        ]

        self.patient_id = "default_patient"

        # Prevent duplicate delivery of the same scheduled
        # reminder within the same day.
        self.dispatched_schedules = set()

        mqtt_conf = self.config["mqtt"]
        self.client = MQTTClient(
            "reminder_scheduler",
            mqtt_conf["broker"],
            mqtt_conf["port"],
            self.notify,
        )

    def register(self):
        self.registry.register({
            "registerType": "service",
            "id": "reminder_scheduler",
            "type": "reminder_scheduler",
            "attribute": {
                "inputs": self.config["alert_topics"],
                "output": self.config["notification_topic"],
            },
        })

    def load_catalog_settings(self):
        """
        Retrieve time-based reminder schedules and patient ID
        from System Catalog.
        """
        setting = self.registry.get_setting()

        schedules = setting.get("time_based_schedules")

        if isinstance(schedules, list) and schedules:
            self.time_schedules = schedules

        self.patient_id = setting.get(
            "patientId",
            self.patient_id,
        )

    def start(self):
        self.register()
        self.load_catalog_settings()

        self.client.start()
        self.client.subscribe_many(
            self.config["alert_topics"]
        )

        # Continuously check time-based reminder conditions.
        self.scheduler_thread = threading.Thread(
            target=self._time_scheduler_loop,
            daemon=True,
        )
        self.scheduler_thread.start()

    def _time_scheduler_loop(self):
        while True:
            self.check_time_schedules()
            time.sleep(30)

    def check_time_schedules(self, current_time=None):
        """
        Trigger scheduled reminders when a configured
        time condition is reached.
        """
        now = current_time or datetime.now()

        current_hm = now.strftime("%H:%M")
        date_prefix = now.strftime("%Y-%m-%d")

        for index, sched in enumerate(
            self.time_schedules
        ):
            if current_hm != sched.get("time"):
                continue

            # Prevent duplicate reminders if this loop runs
            # more than once during the same minute.
            schedule_id = (
                f"{date_prefix}_"
                f"{sched.get('time')}_"
                f"{sched.get('type')}_"
                f"{index}"
            )

            if schedule_id in self.dispatched_schedules:
                continue

            self.dispatched_schedules.add(
                schedule_id
            )

            self.dispatch_reminder(
                patientId=self.patient_id,
                kind=sched.get(
                    "type",
                    "general",
                ),
                priority=int(
                    sched.get(
                        "priority",
                        3,
                    )
                ),
                message=sched.get(
                    "message",
                    "Scheduled rehabilitation reminder",
                ),
                condition="time-based",
            )

    def notify(self, topic, payload):
        """
        Handle real-time Controller alerts and convert
        alert severity into reminder priority.
        """
        raw_severity = payload.get(
            "severity",
            "low",
        )

        priority = {
            "high": 1,
            "medium": 2,
            "low": 3,
        }.get(
            raw_severity,
            3,
        )

        message = payload.get(
            "message",
            "New rehabilitation reminder",
        )

        kind = payload.get(
            "kind",
            "general",
        )

        self.dispatch_reminder(
            patientId=payload.get(
                "patientId",
                self.patient_id,
            ),
            kind=kind,
            priority=priority,
            message=message,
            condition="event-based",
        )

    def dispatch_reminder(
        self,
        patientId,
        kind,
        priority,
        message,
        condition,
    ):
        """
        Publish both scheduled and event-based reminders
        through the common notification topic.
        """
        self.client.publish(
            self.config["notification_topic"],
            {
                "patientId": patientId,
                "priority": priority,
                "kind": kind,
                "condition": condition,
                "message": message,
            },
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--config",
        default="configs/controllers.json",
    )

    args = parser.parse_args()

    service = ReminderScheduler(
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