import argparse
import time
import json
import urllib.request
from collections import deque

from common.config import load_json
from common.mqtt_client import MQTTClient
from common.registry import RegistryClient

class ActivityController:
    def __init__(self, config_path: str):
        self.config = load_json(config_path)
        self.registry = RegistryClient(self.config["catalog_url"])
        self.window = deque()
        self.inactive_since = None
        
        # ==========================================
        # V0.7 IMPLEMENTATION: Adaptive Variables
        # ==========================================
        self.patient_profile = "Average"  # Active, Average, or Weak
        self.adaptive_motion_threshold = int(self.config.get("inactivity_motion_threshold", 20))
        self.adaptive_alert_after_sec = int(self.config.get("inactivity_alert_after_sec", 120))
        
        self.last_profile_update_time = 0
        # Prototype value: Update profile periodically (e.g., every 1 hour). Set to 60s for easier testing.
        self.update_interval_sec = 3600  

        mqtt_conf = self.config["mqtt"]
        self.client = MQTTClient("activity_controller", mqtt_conf["broker"], mqtt_conf["port"], self.notify)

    def register(self):
        self.registry.register({
            "registerType": "service",
            "id": "activity_controller",
            "type": "activity_controller",
            "attribute": {"input": self.config["activity_topic"], "outputs": [self.config["activity_alert_topic"], self.config["activity_summary_topic"]]},
        })

    def start(self):
        self.register()
        self.client.start()
        self.client.subscribe(self.config["activity_topic"])
        # Perform initial profile update at startup
        self.update_patient_profile()

    # ==========================================
    # V0.7 IMPLEMENTATION: Machine Learning & Profile
    # ==========================================
    def _kmeans_1d(self, data, k=3, max_iters=10):
        """Simple 1D K-means clustering for historical activity data."""
        if not data or len(set(data)) < k:
            return None
            
        # Initialize centroids by sorting and picking evenly spaced points
        unique_data = sorted(list(set(data)))
        centroids = [unique_data[i * len(unique_data) // k] for i in range(k)]
        
        for _ in range(max_iters):
            clusters = [[] for _ in range(k)]
            for point in data:
                distances = [abs(point - c) for c in centroids]
                cluster_idx = distances.index(min(distances))
                clusters[cluster_idx].append(point)
                
            new_centroids = []
            for cluster in clusters:
                if cluster:
                    new_centroids.append(sum(cluster) / len(cluster))
                else:
                    new_centroids.append(0)
            
            if new_centroids == centroids:
                break
            centroids = new_centroids
            
        return sorted(centroids)

    def update_patient_profile(self, patient_id="default_patient"):
        """
        V0.7 Requirement: Retrieves historical data, applies K-means, 
        and adapts inactivity thresholds and reminder frequency.
        """
        # 1. REST request to System Catalog: target activity level (Prototype simulation)
        target_activity_level = "Medium" 
        
        # 2. REST request to ThingSpeak Adaptor: historical activity data (Prototype simulation)
        # Using dummy data to simulate historical motion frequencies since ThingSpeak is not fully integrated yet
        historical_data = [10, 12, 15, 45, 50, 48, 85, 90, 88, 11, 47, 89] 
        
        try:
            # V0.7: Applies machine learning (K-means clustering)
            centroids = self._kmeans_1d(historical_data, k=3)
            
            if centroids:
                # 3 centroids: Weak (lowest), Average (middle), Active (highest)
                # Compare current recent avg (simulated as 50) against centroids
                recent_avg = 50 
                distances = [abs(recent_avg - c) for c in centroids]
                closest_idx = distances.index(min(distances))
                
                if closest_idx == 2:
                    self.patient_profile = "Active"
                    self.adaptive_motion_threshold = 30    # Needs higher motion to be considered active
                    self.adaptive_alert_after_sec = 3600   # Prototype: 1 hour reminder
                elif closest_idx == 1:
                    self.patient_profile = "Average"
                    self.adaptive_motion_threshold = 20
                    self.adaptive_alert_after_sec = 2400   # Prototype: 40 mins reminder
                else:
                    self.patient_profile = "Weak"
                    self.adaptive_motion_threshold = 10    # Needs lower motion to be considered active
                    self.adaptive_alert_after_sec = 1800   # Prototype: 30 mins reminder (needs frequent reminders)
                    
        except Exception as e:
            print(f"Profile update failed, keeping defaults: {e}")
            
        self.last_profile_update_time = time.time()
        print(f"Profile updated to: {self.patient_profile}, Threshold: {self.adaptive_motion_threshold}, Alert Freq: {self.adaptive_alert_after_sec}s")

    def notify(self, topic, payload):
        now = time.time()
        patient_id = payload.get("patientId", "unknown")
        
        # V0.7 Requirement: Periodically updates the patient profile
        if now - self.last_profile_update_time >= self.update_interval_sec:
            self.update_patient_profile(patient_id)

        # Existing A's logic: Aggregates activity data over time windows
        self.window.append((now, int(payload.get("motion_count", 0))))
        cutoff = now - int(self.config.get("activity_window_sec", 60))
        while self.window and self.window[0][0] < cutoff:
            self.window.popleft()
            
        total_motion = sum(value for _, value in self.window)
        
        # V0.7 Requirement: Detects inactivity using ADAPTIVE threshold
        status = "inactive" if total_motion < self.adaptive_motion_threshold else "active"
        
        if status == "inactive":
            self.inactive_since = self.inactive_since or now
        else:
            self.inactive_since = None
            
        # V0.7 Requirement: Output patient activity profile in summary
        self.client.publish(self.config["activity_summary_topic"], {
            "patientId": patient_id,
            "window_sec": self.config.get("activity_window_sec", 60),
            "motion_total": total_motion,
            "status": status,
            "profile": self.patient_profile  # V0.7 Gap filled
        })
        
        # V0.7 Requirement: Generates a sedentary event if inactivity persists beyond adapted duration
        if self.inactive_since and now - self.inactive_since >= self.adaptive_alert_after_sec:
            self.client.publish(self.config["activity_alert_topic"], {
                "patientId": patient_id,
                "severity": "medium",
                "kind": "activity",
                "message": f"Prolonged inactivity detected for at least {self.adaptive_alert_after_sec} seconds",
                "reminder": "Time to move reminder" # V0.7 Gap filled
            })
            self.inactive_since = now  # Reset to avoid spamming, wait for next interval


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/controllers.json")
    args = parser.parse_args()
    service = ActivityController(args.config)
    service.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        service.client.stop()
