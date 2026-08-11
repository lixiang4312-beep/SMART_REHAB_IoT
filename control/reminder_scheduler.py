import argparse
import time
import threading
from datetime import datetime

from common.config import load_json
from common.mqtt_client import MQTTClient
from common.registry import RegistryClient


class ReminderScheduler:
    def __init__(self, config_path: str):
        self.config = load_json(config_path)
        self.registry = RegistryClient(self.config["catalog_url"])
        
        # ==========================================
        # V0.7 IMPLEMENTATION: Time-based schedules
        # ==========================================
        # Prototype: Simulated REST retrieval from System Catalog
        self.time_schedules = [
            {"time": "08:00", "type": "medication", "message": "Take your medication at 08:00", "priority": 1},
            {"time": "20:00", "type": "medication", "message": "Take your medication at 20:00", "priority": 1},
            {"time": "10:00", "type": "activity", "message": "Morning stretch reminder", "priority": 3}
        ]
        self.dispatched_schedules = set()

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
        
        # V0.7 IMPLEMENTATION: Background thread to continuously check time conditions
        self.scheduler_thread = threading.Thread(target=self._time_scheduler_loop, daemon=True)
        self.scheduler_thread.start()

    def _time_scheduler_loop(self):
        """Background loop for time-based reminders."""
        while True:
            self.check_time_schedules()
            time.sleep(30) # Check every 30 seconds

    def check_time_schedules(self, current_time=None):
        """V0.7 Requirement: Triggers reminders based on Time conditions."""
        now = current_time or datetime.now()
        current_hm = now.strftime("%H:%M")
        date_prefix = now.strftime("%Y-%m-%d")

        for sched in self.time_schedules:
            if current_hm == sched["time"]:
                # Unique ID to prevent multiple identical alerts in the same minute
                sched_id = f"{date_prefix}_{sched['time']}_{sched['type']}"
                if sched_id not in self.dispatched_schedules:
                    self.dispatched_schedules.add(sched_id)
                    
                    self.dispatch_reminder(
                        patientId="default_patient",
                        kind=sched["type"],
                        priority=sched["priority"],
                        message=sched["message"],
                        condition="time-based"
                    )

    def notify(self, topic, payload):
        """V0.7 Requirement: Triggers reminders based on Event conditions (real-time alerts)."""
        raw_severity = payload.get("severity", "low")
        priority = {"high": 1, "medium": 2, "low": 3}.get(raw_severity, 3)
        
        message = payload.get("message", "New rehabilitation reminder")
        kind = payload.get("kind", "general")
        
        self.dispatch_reminder(
            patientId=payload.get("patientId"),
            kind=kind,
            priority=priority,
            message=message,
            condition="event-based"
        )

    def dispatch_reminder(self, patientId, kind, priority, message, condition):
        """
        V0.7 Requirement: Combines scheduled events with real-time alerts & Uses priority logic.
        Missed medication (priority 1) > Inactivity reminder (priority 2 or 3).
        """
        self.client.publish(self.config["notification_topic"], {
            "patientId": patientId,
            "priority": priority,
            "kind": kind,
            "condition": condition,
            "message": message,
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
