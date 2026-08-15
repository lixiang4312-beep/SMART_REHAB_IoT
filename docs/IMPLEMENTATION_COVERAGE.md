# Implementation Coverage

This document maps the proposal functions to the current prototype implementation.

## Implemented

| Proposal function | Current implementation |
|---|---|
| Raspberry Pi device connector | `connector/raspberry_pi_connector.py` registers virtual sensors and publishes simulated streams. |
| System Catalog | `catalog/system_catalog.py` provides REST registration, settings, device/service lookup, and idempotent re-registration. |
| MQTT message broker | External Mosquitto broker on `localhost:1883`, used by all services. |
| Body temperature monitoring | `control/vital_signs_controller.py` publishes moving-average summaries, fever alerts, and rapid-rise alerts. |
| Activity and sedentary monitoring | `control/activity_controller.py` computes rolling motion totals and prolonged inactivity alerts. |
| Sleep analysis | `control/sleep_controller.py` computes a simple sleep quality score from night activity. |
| Medication adherence | `control/medication_controller.py` classifies pillbox events as `on_time` or `delayed`, detects missed schedules after service startup, and publishes adherence counters. |
| Reminder scheduling | `control/reminder_scheduler.py` converts alerts into prioritized reminders and publishes routine medication reminders near configured schedule times. |
| Local historical storage | `adapter/thingspeak_adapter.py` stores summaries and reminders in `data/timeseries.jsonl`. |
| Dashboard backend/UI | `dashboard/dashboard_backend.py` serves a browser dashboard and JSON endpoints through REST. |
| Telegram notification module | `notification/telegram_bot.py` subscribes to alert/reminder topics and supports dry-run or real Telegram delivery when network access and credentials are available. |
| ThingSpeak upload module | `adapter/thingspeak_adapter.py` optionally maps summaries to ThingSpeak fields and posts updates when enabled. |

## Partially Implemented Or Prototype-Level

| Proposal function | Current status |
|---|---|
| Real biomedical sensors | Simulated data streams are used. Real sensors can be integrated by replacing connector data generation. |
| Historical activity baseline / profiles | Activity uses threshold-based rolling windows. Profile classification such as Active/Average/Weak is not implemented. |
| Sleep duration after exact sleep window | Current sleep logic uses rolling night activity summaries rather than a full overnight batch report. |
| Medication persistence across restarts | Missed/taken adherence counters are held in memory during one service run. They reset when the medication controller restarts, and the prototype does not retroactively mark schedules before startup as missed. |
| ThingSpeak cloud verification | Code path exists, but real upload requires channel credentials and external network access. |
| Telegram real delivery | Code path exists, but real delivery requires bot token, chat id, and access to `api.telegram.org`. |
| Persistent Catalog storage | Catalog stores registrations in memory for the prototype. Restarting the catalog clears device/service registrations until services register again. |

## Not Implemented Intentionally

| Function | Reason |
|---|---|
| Medical diagnosis | The project is an IoT prototype and does not provide clinical diagnosis. |
| Heavy machine learning | The proposal allows threshold-based logic for the first prototype. This is easier to validate on Raspberry Pi. |
| Cloud-dependent real-time control | Controllers make decisions locally. ThingSpeak is storage/visualization only. |
