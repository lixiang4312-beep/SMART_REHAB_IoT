import argparse
import time
import threading
from datetime import datetime, timedelta

from common.config import load_json
from common.mqtt_client import MQTTClient
from common.registry import RegistryClient


class MedicationController:
    def __init__(self, config_path: str):
        self.config = load_json(config_path)
        self.registry = RegistryClient(self.config["catalog_url"])
        self.events = []
        
        # ==========================================
        # V0.7 IMPLEMENTATION: Configuration & Adherence Tracking
        # ==========================================
        # Prototype: Simulated REST retrieval of medication schedule from System Catalog
        self.simulated_rest_schedule = ["08:00", "13:00", "20:00"]
        
        # Adherence tracking storage
        self.adherence_stats = {"total_taken": 0, "total_missed": 0}
        self.evaluated_schedules = set()  # To prevent duplicate alerts for the same schedule slot
        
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
        
        # V0.7 IMPLEMENTATION: Background thread to continuously monitor for MISSED medications
        self.check_thread = threading.Thread(target=self._check_missed_loop, daemon=True)
        self.check_thread.start()

    def _check_missed_loop(self):
        """Background loop to periodically check for missed medications."""
        while True:
            self.check_missed()
            time.sleep(10) # Check every 10 seconds

    def check_missed(self, current_time=None):
        """V0.7 Requirement: Detects Missed medication (no event within allowed window)"""
        now = current_time or datetime.now()
        allowed = int(self.config.get("medication_allowed_delay_min", 30))
        
        for sched in self.simulated_rest_schedule:
            hour, minute = [int(x) for x in sched.split(":")]
            sched_time = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            sched_id = sched_time.strftime("%Y-%m-%d %H:%M")
            
            if sched_id in self.evaluated_schedules:
                continue
            
            # If current time is strictly past the allowed delay window, it's a missed medication
            if now > sched_time + timedelta(minutes=allowed):
                self.evaluated_schedules.add(sched_id)
                self.adherence_stats["total_missed"] += 1
                
                self.client.publish(self.config["medication_alert_topic"], {
                    "patientId": "default_patient", # In absence of pillbox event, default is used
                    "severity": "high",
                    "kind": "medication",
                    "message": f"Missed medication for schedule {sched}",
                })
                self._publish_summary(patientId="default_patient", event="missed_check", status="missed", nearest=sched)

    def _publish_summary(self, patientId, event, status, nearest):
        """V0.7 Requirement: Output adherence statistics in summary"""
        total = self.adherence_stats["total_taken"] + self.adherence_stats["total_missed"]
        rate = round((self.adherence_stats["total_taken"] / total * 100), 1) if total > 0 else 100.0
        
        self.client.publish(self.config["medication_summary_topic"], {
            "patientId": patientId,
            "event": event,
            "status": status,
            "nearest_schedule": nearest,
            # V0.7 Added Outputs:
            "total_taken": self.adherence_stats["total_taken"],
            "total_missed": self.adherence_stats["total_missed"],
            "adherence_rate_percent": rate
        })

    def notify(self, topic, payload):
        if payload.get("event") != "open":
            return
        now = datetime.fromtimestamp(payload.get("timestamp", time.time()))
        self.events.append(now)
        
        status, scheduled = self.classify(now)
        
        # V0.7 IMPLEMENTATION: Mark schedule as taken and update stats
        if status != "unscheduled" and scheduled:
            hour, minute = [int(x) for x in scheduled.split(":")]
            sched_time = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            sched_id = sched_time.strftime("%Y-%m-%d %H:%M")
            
            if sched_id not in self.evaluated_schedules:
                self.evaluated_schedules.add(sched_id)
                self.adherence_stats["total_taken"] += 1

        if status == "delayed":
            self.client.publish(self.config["medication_alert_topic"], {
                "patientId": payload.get("patientId"),
                "severity": "medium",
                "kind": "medication",
                "message": f"Medication taken late for schedule {scheduled}",
            })
            
        self._publish_summary(payload.get("patientId"), "pillbox_open", status, scheduled)

    def classify(self, actual_time):
        allowed = int(self.config.get("medication_allowed_delay_min", 30))
        best = None
        best_delta = None
        # V0.7 IMPLEMENTATION: Use the simulated REST schedule
        for scheduled in self.simulated_rest_schedule:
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
