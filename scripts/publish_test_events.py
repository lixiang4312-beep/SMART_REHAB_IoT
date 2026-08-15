import argparse
import json
import time
import urllib.error
import urllib.request
from datetime import datetime

try:
    import paho.mqtt.client as mqtt
except ImportError as exc:
    raise RuntimeError("paho-mqtt is not installed. Activate .venv and run: pip install -r requirements.txt") from exc

from common.config import load_json


def publish_json(client, topic, payload):
    payload = dict(payload)
    payload.setdefault("timestamp", time.time())
    client.publish(topic, json.dumps(payload), qos=1)
    print(f"published {topic}: {payload}")


def get_json(url, timeout=3):
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def midday_timestamp():
    now = datetime.now()
    return now.replace(hour=12, minute=0, second=0, microsecond=0).timestamp()


def main():
    parser = argparse.ArgumentParser(description="Publish deterministic MQTT events for end-to-end demo testing.")
    parser.add_argument("--config", default="configs/controllers.json")
    parser.add_argument("--adapter-url", default="http://127.0.0.1:8092")
    parser.add_argument("--include-activity-alert", action="store_true", help="Also wait long enough to trigger inactivity alert.")
    args = parser.parse_args()

    config = load_json(args.config)
    mqtt_conf = config["mqtt"]
    patient_id = "patient_001"

    client = mqtt.Client(client_id=f"manual_test_{int(time.time())}", clean_session=True)
    client.connect(mqtt_conf["broker"], int(mqtt_conf["port"]), keepalive=60)
    client.loop_start()
    time.sleep(0.5)

    base = {"patientId": patient_id, "source": "manual_test"}

    print("\n1. Trigger fever detection")
    for seq in range(1, int(config.get("moving_average_window", 5)) + 2):
        publish_json(client, config["temperature_topic"], {**base, "sequence": seq, "temperature_c": 38.8})
        time.sleep(0.35)

    print("\n2. Trigger sleep summary")
    publish_json(client, config["night_activity_topic"], {**base, "sequence": 1, "motion_count": 12})
    time.sleep(0.5)

    print("\n3. Trigger delayed medication event")
    publish_json(client, config["pillbox_topic"], {**base, "sequence": 1, "timestamp": midday_timestamp(), "event": "open"})
    time.sleep(0.5)

    if args.include_activity_alert:
        alert_after = int(config.get("inactivity_alert_after_sec", 120))
        print(f"\n4. Trigger inactivity alert. This waits about {alert_after + 2} seconds.")
        publish_json(client, config["activity_topic"], {**base, "sequence": 1, "motion_count": 0})
        time.sleep(alert_after + 2)
        publish_json(client, config["activity_topic"], {**base, "sequence": 2, "motion_count": 0})
    else:
        print("\n4. Skipped slow inactivity alert. Add --include-activity-alert to test it.")

    time.sleep(3)
    client.loop_stop()
    client.disconnect()

    print("\nLatest adapter data:")
    try:
        latest = get_json(args.adapter_url.rstrip("/") + "/latest")
        for topic, row in sorted((latest.get("data") or {}).items()):
            print(f"- {topic}: {row.get('payload')}")
    except (urllib.error.URLError, TimeoutError) as exc:
        print(f"adapter query failed: {exc}")


if __name__ == "__main__":
    main()
