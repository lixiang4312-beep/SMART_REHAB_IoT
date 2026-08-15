import argparse
import time
import requests

from common.config import load_json
from common.mqtt_client import MQTTClient
from common.registry import RegistryClient


class TelegramNotifier:
    def __init__(self, config_path: str):
        self.config = load_json(config_path)
        self.registry = RegistryClient(self.config["catalog_url"])
        mqtt_conf = self.config["mqtt"]
        self.client = MQTTClient("telegram_notifier", mqtt_conf["broker"], mqtt_conf["port"], self.notify)

    def register(self):
        self.registry.register({
            "registerType": "service",
            "id": "telegram_notifier",
            "type": "telegram_notifier",
            "attribute": {"inputs": self.config["topics"]},
        })

    def start(self):
        self.register()
        self.client.start()
        self.client.subscribe_many(self.config["topics"])

    def notify(self, topic, payload):
        message = payload.get("message") or f"New event from {topic}: {payload}"
        token = self.config.get("bot_token", "")
        chat_ids = self.config.get("chat_ids", [])
        if not token or not chat_ids:
            print(f"[telegram] dry-run: {message}")
            return
        for chat_id in chat_ids:
            try:
                response = requests.post(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    data={"chat_id": chat_id, "text": message},
                    timeout=5,
                )
                print(f"[telegram] sent to {chat_id}: {response.status_code}")
            except requests.RequestException as exc:
                print(f"[telegram] send failed: {exc}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/telegram.json")
    args = parser.parse_args()
    service = TelegramNotifier(args.config)
    service.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        service.client.stop()
