import argparse
import time
from collections import deque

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
        self.client = MQTTClient("sleep_controller", mqtt_conf["broker"], mqtt_conf["port"], self.notify)

        # ==========================================
        # V0.7 IMPLEMENTATION: Configuration & Baselines
        # ==========================================
        # Prototype: Simulated REST retrieval from System Catalog
        self.night_schedule = {"start": 22, "end": 6} 
        # Prototype: Simulated REST retrieval from ThingSpeak Adaptor (historical baseline)
        self.historical_baseline_score = 85.0 

    def register(self):
        self.registry.register({
            "registerType": "service",
            "id": "sleep_controller",
            "type": "sleep_controller",
            "attribute": {"input": self.config["night_activity_topic"], "outputs": [self.config["sleep_summary_topic"]]},
        })

    def start(self):
        self.register()
        self.client.start()
        self.client.subscribe(self.config["night_activity_topic"])

    def notify(self, topic, payload):
        now = time.time()
        motion = int(payload.get("motion_count", 0))
        self.window.append((now, motion))
        
        cutoff = now - int(self.config.get("sleep_window_sec", 300))
        while self.window and self.window[0][0] < cutoff:
            self.window.popleft()
            
        interval = int(self.config.get("sleep_summary_interval_sec", 60))
        if now - self.last_summary < interval:
            return
            
        self.last_summary = now
        movements = [value for _, value in self.window]
        
        if not movements:
            return

        # ==========================================
        # V0.7 IMPLEMENTATION: Sleep Metrics
        # ==========================================
        # 1. Sleep Duration
        sleep_duration_sec = self.window[-1][0] - self.window[0][0]
        sleep_duration_hours = round(sleep_duration_sec / 3600.0, 4) # Rounded for prototype precision

        # 2. Adaptive Awakening Threshold 
        # If historical baseline is poor, system becomes more sensitive to awakenings
        if self.historical_baseline_score < 75.0:
            adaptive_threshold = max(4, int(self.config.get("awakening_motion_threshold", 8)) - 2)
        else:
            adaptive_threshold = int(self.config.get("awakening_motion_threshold", 8))

        # Number of awakenings using adaptive threshold
        restlessness = sum(1 for value in movements if value >= adaptive_threshold)
        
        # 3. Statistical Aggregation (Mean & Variance)
        mean_motion = sum(movements) / len(movements)
        variance_motion = sum((x - mean_motion) ** 2 for x in movements) / len(movements)
        
        avg_motion = round(mean_motion, 2)
        var_motion = round(variance_motion, 2)
        
        # Score Calculation (Preserved A's logic)
        score = max(0, min(100, 100 - restlessness * 12 - avg_motion * 2))
        
        # 4. Historical Baseline Comparison
        baseline_deviation = round(score - self.historical_baseline_score, 1)

        self.client.publish(self.config["sleep_summary_topic"], {
            "patientId": payload.get("patientId"),
            "sleep_quality_score": round(score, 1),
            "restlessness_events": restlessness,
            "average_motion": avg_motion,
            # V0.7 Added Outputs:
            "variance_motion": var_motion,
            "sleep_duration_hours": sleep_duration_hours,
            "historical_baseline_deviation": baseline_deviation,
            "night_schedule_applied": f"{self.night_schedule['start']}:00-{self.night_schedule['end']}:00"
        })

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/controllers.json")
    args = parser.parse_args()
    service = SleepController(args.config)
    service.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        service.client.stop()
