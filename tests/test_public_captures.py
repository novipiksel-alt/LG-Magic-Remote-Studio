"""Keep release fixtures limited to anonymous MR15RA sensor records."""

import gzip
import json
from math import isfinite
from pathlib import Path


def test_public_captures_have_only_sensor_data_and_relative_times():
    labels = {
        "rest", "up", "down", "left", "right", "drag", "red_only", "left_arrow",
        "red", "mute", "volume_up", "volume_down", "ch_up", "ch_down", "wheel_down",
        "Power 1", "Power 2",
    }
    captures = sorted(Path(__file__).with_name("fixtures").glob("*.jsonl.gz"))
    assert captures
    for path in captures:
        compressed = path.read_bytes()
        assert compressed[:8] == bytes.fromhex("1f8b080000000000"), path
        rows = [json.loads(line) for line in gzip.decompress(compressed).splitlines()]
        assert rows and rows[0]["t_ms"] == 0, path
        previous = 0
        for row in rows:
            assert set(row) <= {"hex", "t_ms", "label"}, path
            assert row.get("label") in labels | {None}, path
            assert isfinite(row["t_ms"]) and row["t_ms"] >= previous, path
            previous = row["t_ms"]
            report = bytes.fromhex(row["hex"])
            assert len(report) == 20 and report[0] == 0xFD, path
