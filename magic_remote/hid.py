"""Read-only discovery and report handling for the MR15RA."""
import os
import re
import selectors
import struct
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

MODEL = "LGE MR15RA"
BLUETOOTH_HID = 5
MODEL_ID = (0x000F, 0x3412)
MOTION_ID = 0xFD
MOTION_SIZE = 20
MOTION_WORDS = struct.Struct(">6h")


def address(value):
    if not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", value):
        raise ValueError("Očekivana je Bluetooth MAC adresa.")
    return value.upper()


@dataclass(frozen=True)
class Device:
    node: Path
    sysfs: Path
    mac: str

    def descriptor(self):
        return (self.sysfs / "device/report_descriptor").read_bytes()

    def connected(self):
        return self.sysfs.exists() and self.node.exists()


def discover(mac=None, sysfs=Path("/sys/class/hidraw"), dev=Path("/dev")):
    target = address(mac) if mac else None
    devices = []
    for entry in sorted(sysfs.glob("hidraw[0-9]*")):
        try:
            resolved = entry.resolve(strict=True)
            props = dict(
                line.split("=", 1)
                for line in (resolved / "device/uevent").read_text().splitlines()
                if "=" in line
            )
            bus, vendor, product = (int(part, 16) for part in props["HID_ID"].split(":"))
            unique = address(props["HID_UNIQ"])
        except (OSError, KeyError, ValueError):
            continue
        if bus != BLUETOOTH_HID or (target and unique != target):
            continue
        if (vendor, product) == MODEL_ID or props.get("HID_NAME") == MODEL:
            devices.append(Device(dev / entry.name, resolved, unique))
    return devices


@dataclass(frozen=True)
class Layout:
    kind: str
    report_id: int | None
    bits: int

    @property
    def size(self):
        return (self.bits + 7) // 8 + (self.report_id is not None)


def parse_descriptor(data):
    """Summarize Input/Output/Feature sizes, including padding and the report ID."""
    cursor = 0
    globals_ = {7: 0, 8: None, 9: 0}
    stack = []
    lengths = {}
    collections = 0
    kinds = {8: "Input", 9: "Output", 11: "Feature"}
    while cursor < len(data):
        prefix = data[cursor]
        cursor += 1
        if prefix == 0xFE:
            if cursor + 2 > len(data):
                raise ValueError("Nepotpuno zaglavlje HID stavke.")
            end = cursor + 2 + data[cursor]
            if end > len(data):
                raise ValueError("Nepotpuna duga HID stavka.")
            cursor = end
            continue
        size = (0, 1, 2, 4)[prefix & 3]
        end = cursor + size
        if end > len(data):
            raise ValueError("Nepotpuna HID stavka.")
        value = int.from_bytes(data[cursor:end], "little")
        cursor = end
        item_type = (prefix >> 2) & 3
        tag = prefix >> 4
        if item_type == 1:
            if tag in globals_:
                if tag == 8 and not 1 <= value <= 255:
                    raise ValueError("Nevažeći HID report ID.")
                globals_[tag] = value
            elif tag == 10:
                stack.append(globals_.copy())
            elif tag == 11:
                if not stack:
                    raise ValueError("HID Pop bez prethodnog Push.")
                globals_ = stack.pop()
        elif item_type == 0:
            if tag in kinds:
                key = kinds[tag], globals_[8]
                lengths[key] = lengths.get(key, 0) + globals_[7] * globals_[9]
            elif tag == 10:
                collections += 1
            elif tag == 12:
                collections -= 1
                if collections < 0:
                    raise ValueError("Nevažeći kraj HID kolekcije.")
    if stack or collections:
        raise ValueError("Nepotpuna HID struktura.")
    return [Layout(kind, report_id, bits) for (kind, report_id), bits in lengths.items()]


@dataclass(frozen=True)
class Report:
    at: float
    data: bytes

    @property
    def report_id(self):
        return self.data[0]

    @property
    def sequence_candidate(self):
        if self.report_id == MOTION_ID and len(self.data) == MOTION_SIZE:
            return self.data[2]
        return None

    @property
    def channels(self):
        # Current working hypothesis, based on the supplied 20-byte sample.
        if self.report_id == MOTION_ID and len(self.data) == MOTION_SIZE:
            return MOTION_WORDS.unpack_from(self.data, 5)
        return None

    @property
    def live_motion(self):
        # The MR15RA also emits 20-byte FD frames with frozen sensor words
        # outside motion mode. Their button/status bytes remain observable.
        return self.report_id == MOTION_ID and len(self.data) == MOTION_SIZE and self.data[3] & 3 == 1

    def classification(self, layouts):
        expected = next((item.size for item in layouts
                         if item.kind == "Input" and item.report_id == self.report_id), None)
        if expected is None:
            return "nepoznat ID"
        if len(self.data) != expected:
            return f"deskriptor {expected} B"
        return "dužina odgovara"


class Reader:
    def __init__(self, device):
        self.fd = os.open(device.node, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        self.selector = selectors.DefaultSelector()
        try:
            self.selector.register(self.fd, selectors.EVENT_READ)
        except BaseException:
            self.close()
            raise

    def read(self, timeout=0.2):
        if not self.selector.select(timeout):
            return None
        try:
            data = os.read(self.fd, 4096)
        except BlockingIOError:
            return None
        if not data:
            raise OSError("HIDRAW je zatvoren.")
        return Report(monotonic(), data)

    def close(self):
        self.selector.close()
        os.close(self.fd)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
