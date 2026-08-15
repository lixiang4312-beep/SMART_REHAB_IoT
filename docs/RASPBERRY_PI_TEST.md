# Raspberry Pi Test Guide

## 1. Install system dependencies

```bash
sudo apt update
sudo apt install -y python3 python3-pip mosquitto mosquitto-clients
sudo systemctl enable mosquitto
sudo systemctl start mosquitto
```

## 2. Install Python dependencies

```bash
cd SMART-REHAB-IOT
python3 -m pip install -r requirements.txt
```

## 3. Run a quick catalog smoke test

```bash
python3 scripts/smoke_test.py
```

## 4. Run the local demo

```bash
chmod +x scripts/run_pi_demo.sh
./scripts/run_pi_demo.sh
```

Open the dashboard from the Raspberry Pi itself:

```text
http://127.0.0.1:8093
```

From another device on the same network, replace `127.0.0.1` with the Raspberry Pi IP address.

## 5. Observe MQTT traffic

In another terminal:

```bash
mosquitto_sub -h localhost -t '/rehab/patient_001/#' -v
```

## 6. Publish deterministic test events

While the demo is running, open another SSH terminal and run:

```bash
cd SMART-REHAB-IOT
source .venv/bin/activate
python scripts/publish_test_events.py
```

This forces fever, sleep summary, and delayed medication paths. To also test the slow inactivity alert, run:

```bash
python scripts/publish_test_events.py --include-activity-alert
```

The current prototype also supports rapid temperature increase alerts, missed medication detection, adherence counters, and routine medication reminders near configured schedule times.

## 7. ThingSpeak

ThingSpeak upload is disabled by default. To enable it, edit `configs/thingspeak.json`:

```json
"thingspeak": {
  "enabled": true,
  "channel_id": "YOUR_CHANNEL_ID",
  "write_api_key": "YOUR_WRITE_API_KEY"
}
```

The platform still works without ThingSpeak because the adapter always writes to `data/timeseries.jsonl`.

## 8. Telegram

Copy the example config:

```bash
cp configs/telegram.json.example configs/telegram.json
```

Add your bot token and chat IDs, then run:

```bash
python3 -m notification.telegram_bot --config configs/telegram.json
```
