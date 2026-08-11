import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import requests

from common.config import load_json
from common.mqtt_client import MQTTClient
from common.registry import RegistryClient
from common.storage import JsonlStore


class ThingSpeakAdapter:
    """Stores platform time-series data and optionally forwards summaries to ThingSpeak."""

    def __init__(self, config_path: str):
        self.config = load_json(config_path)
        self.registry = RegistryClient(self.config["catalog_url"])

        self.summary_topics = self.config.get(
            "summary_topics",
            [],
        )

        self.raw_topics = self.config.get(
            "raw_topics",
            [],
        )

        # Subscribe to both processed summaries and selected
        # raw time-series needed for historical analysis.
        self.input_topics = (
            self.summary_topics
            + self.raw_topics
        )

        self.store = JsonlStore(
            self.config.get(
                "local_store",
                "data/timeseries.jsonl",
            )
        )

        mqtt_conf = self.config["mqtt"]

        self.client = MQTTClient(
            "thingspeak_adapter",
            mqtt_conf["broker"],
            mqtt_conf["port"],
            self.notify,
        )

    def register(self):
        self.registry.register({
            "registerType": "service",
            "id": "thingspeak_adapter",
            "type": "thingspeak_adapter",
            "attribute": {
                "inputs": self.input_topics,
                "rest": self.config.get(
                    "rest_url",
                    "",
                ),
            },
        })

    def start_mqtt(self):
        self.register()
        self.client.start()
        self.client.subscribe_many(
            self.input_topics
        )

    def notify(self, topic, payload):
        # Store both processed summaries and selected raw
        # historical streams.
        self.store.append(topic, payload)

        # Raw streams are stored for REST retrieval only.
        # Only processed summaries are candidates for
        # external ThingSpeak upload.
        if topic in self.summary_topics:
            self.upload_if_configured(
                topic,
                payload,
            )

    def upload_if_configured(self, topic, payload):
        ts = self.config.get(
            "thingspeak",
            {},
        )

        if not ts.get("enabled"):
            return

        channel_id = ts.get("channel_id")
        write_key = ts.get("write_api_key")

        if not channel_id or not write_key:
            return

        fields = self.map_fields(
            topic,
            payload,
        )

        if not fields:
            return

        url = "https://api.thingspeak.com/update"

        data = {
            "api_key": write_key,
            **fields,
        }

        try:
            requests.post(
                url,
                data=data,
                timeout=5,
            )

        except requests.RequestException as exc:
            print(
                f"[thingspeak] upload failed: {exc}"
            )

    def map_fields(self, topic, payload):
        """
        Map processed rehabilitation summaries to ThingSpeak.

        Field 1: Temperature moving average
        Field 2: Activity motion total
        Field 3: Sleep quality score
        Field 4: Medication adherence rate
        Field 5: Sleep duration
        Field 6: Temperature rise rate
        """

        fields = {}

        if "temperature" in topic:
            fields["field1"] = payload.get(
                "moving_average_c",
                payload.get(
                    "temperature_c",
                    "",
                ),
            )

            rate = payload.get(
                "temperature_rate_c_per_min",
                payload.get(
                    "rate_of_change_c_per_min"
                ),
            )

            if rate is not None:
                fields["field6"] = rate

        elif "activity" in topic:
            fields["field2"] = payload.get(
                "motion_total",
                "",
            )

        elif "sleep" in topic:
            fields["field3"] = payload.get(
                "sleep_quality_score",
                "",
            )

            if "sleep_duration_hours" in payload:
                fields["field5"] = payload.get(
                    "sleep_duration_hours"
                )

        elif "medication" in topic:
            if "adherence_rate_percent" in payload:
                fields["field4"] = payload.get(
                    "adherence_rate_percent"
                )

            else:
                status = payload.get(
                    "status",
                    "",
                )

                fields["field4"] = (
                    1 if status == "on_time" else 0
                )

        return fields

    def make_handler(self):
        adapter = self

        class Handler(BaseHTTPRequestHandler):
            def _send(self, payload, code=200):
                data = json.dumps(
                    payload
                ).encode("utf-8")

                self.send_response(code)

                self.send_header(
                    "Content-Type",
                    "application/json",
                )

                self.send_header(
                    "Content-Length",
                    str(len(data)),
                )

                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                parsed = urlparse(
                    self.path
                )

                params = parse_qs(
                    parsed.query
                )

                if parsed.path == "/series":
                    topic = params.get(
                        "topic",
                        [None],
                    )[0]

                    limit = int(
                        params.get(
                            "limit",
                            [200],
                        )[0]
                    )

                    self._send({
                        "status": "success",
                        "data": adapter.store.read(
                            topic=topic,
                            limit=limit,
                        ),
                    })

                elif parsed.path == "/latest":
                    self._send({
                        "status": "success",
                        "data": (
                            adapter.store.latest_by_topic()
                        ),
                    })

                elif parsed.path == "/health":
                    self._send({
                        "status": "ok"
                    })

                else:
                    self._send(
                        {
                            "status": "fail",
                            "errorType": "not found",
                        },
                        404,
                    )

            def log_message(self, fmt, *args):
                print(
                    f"[adapter-rest] {fmt % args}"
                )

        return Handler

    def serve_rest(self):
        rest = self.config.get(
            "rest",
            {},
        )

        host = rest.get(
            "host",
            "0.0.0.0",
        )

        port = int(
            rest.get(
                "port",
                8092,
            )
        )

        server = ThreadingHTTPServer(
            (host, port),
            self.make_handler(),
        )

        print(
            f"[adapter-rest] running at "
            f"http://{host}:{port}"
        )

        server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--config",
        default="configs/thingspeak.json",
    )

    args = parser.parse_args()

    adapter = ThingSpeakAdapter(
        args.config
    )

    adapter.start_mqtt()
    adapter.serve_rest()