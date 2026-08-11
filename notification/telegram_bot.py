import argparse
import threading
import time

import requests

from common.config import load_json
from common.mqtt_client import MQTTClient
from common.registry import RegistryClient


class TelegramNotifier:
    def __init__(self, config_path: str):
        self.config = load_json(config_path)
        self.registry = RegistryClient(
            self.config["catalog_url"]
        )

        # Fallback notification preferences.
        # These are updated from System Catalog at startup.
        self.language = "en"
        self.telegram_enabled = True
        self.summary_reports_enabled = True
        self.thresholds = {}

        # Used to avoid duplicate delivery when the same
        # event arrives from both an alert topic and the
        # Reminder Scheduler.
        self.recent_messages = {}

        mqtt_conf = self.config["mqtt"]

        self.client = MQTTClient(
            "telegram_notifier",
            mqtt_conf["broker"],
            mqtt_conf["port"],
            self.notify,
        )

    def register(self):
        self.registry.register({
            "registerType": "service",
            "id": "telegram_notifier",
            "type": "telegram_notifier",
            "attribute": {
                "inputs": self.config["topics"],
            },
        })

    def load_catalog_preferences(self):
        """
        Retrieve notification preferences and thresholds
        from System Catalog.
        """
        setting = self.registry.get_setting()

        preferences = {}

        # Gemini added notification_settings.
        v07_preferences = setting.get(
            "notification_settings",
            {},
        )

        if isinstance(v07_preferences, dict):
            preferences.update(v07_preferences)

        # A's catalog.json already uses "notification".
        # Explicit configuration takes priority over defaults.
        original_preferences = setting.get(
            "notification",
            {},
        )

        if isinstance(original_preferences, dict):
            preferences.update(original_preferences)

        self.language = preferences.get(
            "language",
            self.language,
        )

        self.telegram_enabled = bool(
            preferences.get(
                "telegram_enabled",
                preferences.get(
                    "telegram_alerts_enabled",
                    self.telegram_enabled,
                ),
            )
        )

        self.summary_reports_enabled = bool(
            preferences.get(
                "summary_reports_enabled",
                True,
            )
        )

        self.thresholds = setting.get(
            "thresholds",
            {},
        )

    def start(self):
        self.register()

        try:
            self.load_catalog_preferences()
        except Exception as exc:
            print(
                "Telegram preferences unavailable, "
                f"keeping defaults: {exc}"
            )

        self.client.start()

        self.client.subscribe_many(
            self.config["topics"]
        )

        # Optional simple Telegram interaction commands.
        if (
            self.telegram_enabled
            and self.config.get("enable_commands", True)
            and self.config.get("bot_token")
            and self.config.get("chat_ids")
        ):
            command_thread = threading.Thread(
                target=self._command_loop,
                daemon=True,
            )
            command_thread.start()

    def _format_summary(self, topic, payload):
        if "/summary/temperature" in topic:
            avg = payload.get(
                "moving_average_c",
                payload.get("temperature_c", "--"),
            )

            status = payload.get(
                "status",
                "unknown",
            )

            trend = payload.get(
                "temperature_rate_c_per_min",
                "--",
            )

            return (
                "Temperature summary: "
                f"{avg} C, status {status}, "
                f"trend {trend} C/min"
            )

        if "/summary/activity" in topic:
            profile = payload.get(
                "profile",
                "Average",
            )

            motion = payload.get(
                "motion_total",
                "--",
            )

            status = payload.get(
                "status",
                "unknown",
            )

            return (
                "Activity summary: "
                f"profile {profile}, "
                f"motion {motion}, "
                f"status {status}"
            )

        if "/summary/sleep" in topic:
            score = payload.get(
                "sleep_quality_score",
                "--",
            )

            duration = payload.get(
                "sleep_duration_hours",
                "--",
            )

            awakenings = payload.get(
                "restlessness_events",
                "--",
            )

            return (
                "Sleep summary: "
                f"score {score}, "
                f"duration {duration} h, "
                f"awakenings/restless events "
                f"{awakenings}"
            )

        if "/summary/medication" in topic:
            adherence = payload.get(
                "adherence_rate_percent",
                "--",
            )

            status = payload.get(
                "status",
                "unknown",
            )

            return (
                "Medication summary: "
                f"status {status}, "
                f"adherence {adherence}%"
            )

        return (
            f"New rehabilitation report "
            f"from {topic}: {payload}"
        )

    def _format_message(self, topic, payload):
        if "/summary/" in topic:
            return self._format_summary(
                topic,
                payload,
            )

        return payload.get(
            "message"
        ) or (
            f"New rehabilitation event "
            f"from {topic}: {payload}"
        )

    def _is_duplicate(self, message):
        """
        Suppress the same message when an alert and its
        Reminder Scheduler copy arrive almost together.
        """
        now = time.time()

        last_time = self.recent_messages.get(
            message
        )

        self.recent_messages[message] = now

        # Remove old entries.
        self.recent_messages = {
            key: value
            for key, value
            in self.recent_messages.items()
            if now - value < 30
        }

        return (
            last_time is not None
            and now - last_time < 5
        )

    def notify(self, topic, payload):
        if not self.telegram_enabled:
            print(
                "[telegram] disabled by "
                "System Catalog preferences"
            )
            return

        if (
            "/summary/" in topic
            and not self.summary_reports_enabled
        ):
            return

        message = self._format_message(
            topic,
            payload,
        )

        if self._is_duplicate(message):
            return

        self.send_message(message)

    def send_message(
        self,
        message,
        chat_id=None,
    ):
        token = self.config.get(
            "bot_token",
            "",
        )

        if chat_id is not None:
            chat_ids = [chat_id]
        else:
            chat_ids = self.config.get(
                "chat_ids",
                [],
            )

        if not token or not chat_ids:
            print(
                f"[telegram] dry-run: {message}"
            )
            return

        for target_chat_id in chat_ids:
            try:
                requests.post(
                    (
                        "https://api.telegram.org/"
                        f"bot{token}/sendMessage"
                    ),
                    data={
                        "chat_id": target_chat_id,
                        "text": message,
                    },
                    timeout=5,
                ).raise_for_status()

            except requests.RequestException as exc:
                print(
                    f"[telegram] send failed: {exc}"
                )

    def _get_adapter_url(self):
        services = self.registry.get_services(
            "thingspeak_adapter"
        )

        service_list = services.get(
            "data",
            [],
        )

        if not service_list:
            return ""

        return (
            service_list[0]
            .get("attribute", {})
            .get("rest", "")
            .rstrip("/")
        )

    def _latest_status_message(self):
        """
        Retrieve latest processed rehabilitation data
        through ThingSpeak Adapter REST.
        """
        adapter_url = self._get_adapter_url()

        if not adapter_url:
            return "Latest status is currently unavailable."

        response = requests.get(
            f"{adapter_url}/latest",
            timeout=5,
        )

        response.raise_for_status()

        latest = response.json().get(
            "data",
            {},
        )

        if not latest:
            return "No rehabilitation data available yet."

        parts = []

        for topic, row in latest.items():
            if "/summary/" not in topic:
                continue

            payload = row.get(
                "payload",
                {},
            )

            parts.append(
                self._format_summary(
                    topic,
                    payload,
                )
            )

        if not parts:
            return "No processed summaries available yet."

        return "\n".join(parts)

    def _handle_command(
        self,
        text,
        chat_id,
    ):
        command = text.strip().lower()

        if command in {
            "/status",
            "/report",
        }:
            try:
                message = (
                    self._latest_status_message()
                )
            except Exception as exc:
                message = (
                    "Unable to retrieve the latest "
                    f"status: {exc}"
                )

            self.send_message(
                message,
                chat_id=chat_id,
            )

        elif command in {
            "/start",
            "/help",
        }:
            self.send_message(
                (
                    "Smart Rehabilitation Bot\n"
                    "/status - latest patient status\n"
                    "/report - latest rehabilitation report"
                ),
                chat_id=chat_id,
            )

    def _command_loop(self):
        """
        Poll Telegram for simple interaction commands.
        """
        token = self.config.get(
            "bot_token",
            "",
        )

        if not token:
            return

        offset = None

        while True:
            try:
                params = {
                    "timeout": 20,
                }

                if offset is not None:
                    params["offset"] = offset

                response = requests.get(
                    (
                        "https://api.telegram.org/"
                        f"bot{token}/getUpdates"
                    ),
                    params=params,
                    timeout=25,
                )

                response.raise_for_status()

                updates = response.json().get(
                    "result",
                    [],
                )

                for update in updates:
                    offset = (
                        update.get(
                            "update_id",
                            0,
                        )
                        + 1
                    )

                    message = update.get(
                        "message",
                        {},
                    )

                    text = message.get(
                        "text",
                        "",
                    )

                    chat_id = (
                        message.get(
                            "chat",
                            {},
                        ).get("id")
                    )

                    if (
                        text
                        and chat_id is not None
                    ):
                        self._handle_command(
                            text,
                            chat_id,
                        )

            except requests.RequestException as exc:
                print(
                    "[telegram] command polling "
                    f"failed: {exc}"
                )
                time.sleep(5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--config",
        default="configs/telegram.json",
    )

    args = parser.parse_args()

    service = TelegramNotifier(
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