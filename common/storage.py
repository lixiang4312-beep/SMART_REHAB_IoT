import json
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional


class JsonlStore:
    """Tiny append-only time-series store for local Raspberry Pi testing."""

    def __init__(self, path: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, topic: str, payload: Dict):
        record = {
            "topic": topic,
            "timestamp": payload.get("timestamp", time.time()),
            "payload": payload,
        }
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")

    def read(self, topic: Optional[str] = None, limit: int = 200) -> List[Dict]:
        if not self.path.exists():
            return []
        rows = []
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if topic is None or row.get("topic") == topic:
                    rows.append(row)
        return rows[-limit:]

    def latest_by_topic(self) -> Dict[str, Dict]:
        latest = {}
        for row in self.read(limit=5000):
            latest[row["topic"]] = row
        return latest
