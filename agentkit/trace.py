"""Append-only JSONL trace of a run: what each stage saw, decided and dropped."""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path


class Tracer:
    def __init__(self, directory: str | Path | None):
        self.run_id = time.strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]
        self.events: list[dict] = []
        self.path: Path | None = None
        if directory is not None:
            folder = Path(directory)
            folder.mkdir(parents=True, exist_ok=True)
            self.path = folder / f"{self.run_id}.jsonl"

    def event(self, stage: str, **data) -> None:
        record = {"run_id": self.run_id, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "stage": stage, **data}
        self.events.append(record)
        if self.path is not None:
            with open(self.path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
