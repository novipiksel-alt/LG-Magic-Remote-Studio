"""Stream raw timestamped reports to a local JSON Lines capture."""
import gzip
import json
from collections import Counter
from pathlib import Path


class Capture:
    def __init__(self, path, layouts):
        self.handle = open(path, "x", encoding="utf-8")
        self.layouts = layouts
        self.started = None
        self.counts = Counter()

    def write(self, report, label=None):
        if report.report_id == 0xFE:
            return
        if self.started is None:
            self.started = report.at
        self.counts[(report.report_id, len(report.data))] += 1
        record = {
            "t_ms": round((report.at - self.started) * 1000, 3),
            "id": f"0x{report.report_id:02X}", "bytes": len(report.data),
            "hex": report.data.hex(" "), "classification": report.classification(self.layouts),
            "channels": report.channels, "sequence_candidate": report.sequence_candidate,
        }
        if label:
            record["label"] = label
        self.handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.handle.close()


def read_capture(path):
    """Reparse saved RAW bytes so analysis uses the current decoder."""
    from .hid import Report
    opener = gzip.open if Path(path).suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as handle:
        previous = -1
        for number, line in enumerate(handle, 1):
            try:
                item = json.loads(line)
                at = float(item["t_ms"])
                data = bytes.fromhex(item["hex"])
                label = item.get("label")
                if (not 0 <= at < float("inf") or at < previous or not data
                        or (label is not None and not isinstance(label, str))):
                    raise ValueError
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(f"Nevažeći JSONL izvještaj u redu {number}.") from exc
            previous = at
            yield Report(at / 1000, data), label


def summarize(path, layouts):
    from collections import defaultdict
    groups = defaultdict(list)
    channels = defaultdict(list)
    sequence = Counter()
    previous = None
    for report, label in read_capture(path):
        groups[(report.report_id, len(report.data), report.classification(layouts))].append(report.at)
        current = report.sequence_candidate
        if current is not None:
            if previous is not None:
                sequence[(current - previous) & 0xFF] += 1
            previous = current
        if label and report.channels is not None:
            channels[label].append(report.channels)
    if not groups:
        raise ValueError("Snimak je prazan.")
    return groups, channels, sequence
