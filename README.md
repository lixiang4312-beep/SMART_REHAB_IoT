# Smart Rehabilitation IoT Platform

This project implements the code side of the smart rehabilitation proposal. It is inspired by the previous Smart Museum IoT project, but adapted for a Raspberry Pi based rehabilitation scenario.

The architecture keeps the same core pattern:

- System Catalog for REST-based service/device registration.
- MQTT broker for runtime sensor streams, summaries, alerts, and reminders.
- Raspberry Pi connector for simulated sensor data.
- Independent controller microservices.
- ThingSpeak adapter for optional historical storage.
- REST dashboard backend.
- Optional Telegram notifier.

## Project structure

```text
SMART-REHAB-IOT/
  catalog/                 System Catalog REST service
  connector/               Raspberry Pi connector and virtual sensors
  control/                 Vital signs, activity, sleep, medication, reminders
  adapter/                 ThingSpeak/local time-series adapter
  dashboard/               REST dashboard backend
  notification/            Optional Telegram notifier
  common/                  Shared MQTT, REST registry, config, storage helpers
  configs/                 Default local Raspberry Pi configs
  docs/                    Architecture, API, MQTT topics, Pi test guide
  scripts/                 Smoke test and demo launch scripts
```

## Quick start on Raspberry Pi

Install dependencies:

```bash
sudo apt update
sudo apt install -y python3 python3-pip mosquitto mosquitto-clients
sudo systemctl enable mosquitto
sudo systemctl start mosquitto

python3 -m pip install -r requirements.txt
```

Run a smoke test:

```bash
python3 scripts/smoke_test.py
```

Run the demo:

```bash
chmod +x scripts/run_pi_demo.sh
./scripts/run_pi_demo.sh
```

Dashboard:

```text
http://127.0.0.1:8093
```

Watch MQTT messages:

```bash
mosquitto_sub -h localhost -t '/rehab/patient_001/#' -v
```

## Service startup order

1. System Catalog
2. ThingSpeak Adapter
3. Controllers
4. Reminder Scheduler
5. Dashboard Backend
6. Raspberry Pi Connector
7. Optional Telegram Notifier

## Run services manually

```bash
python3 -m catalog.system_catalog --config configs/catalog.json
python3 -m adapter.thingspeak_adapter --config configs/thingspeak.json
python3 -m control.vital_signs_controller --config configs/controllers.json
python3 -m control.activity_controller --config configs/controllers.json
python3 -m control.sleep_controller --config configs/controllers.json
python3 -m control.medication_controller --config configs/controllers.json
python3 -m control.reminder_scheduler --config configs/controllers.json
python3 -m dashboard.dashboard_backend --config configs/dashboard.json
python3 -m connector.raspberry_pi_connector --config configs/raspberry_pi_connector.json
```

## Notes

- The platform does not require ThingSpeak to run. The adapter writes local data to `data/timeseries.jsonl`.
- ThingSpeak upload is disabled by default in `configs/thingspeak.json`.
- Telegram is disabled by default. Use `configs/telegram.json.example` as a template.
- Medication, reminder, and sleep schedules can be changed from the dashboard. User changes are stored in `data/user_settings.json` and survive Catalog restarts.
- For a first prototype, the activity controller uses thresholds and short rolling windows instead of heavy machine learning. This is easier to validate on Raspberry Pi and can be extended later.

More details:

- [Architecture](docs/ARCHITECTURE.md)
- [Implementation coverage](docs/IMPLEMENTATION_COVERAGE.md)
- [MQTT topics](docs/MQTT_TOPICS.md)
- [REST API](docs/API.md)
- [Raspberry Pi test guide](docs/RASPBERRY_PI_TEST.md)
