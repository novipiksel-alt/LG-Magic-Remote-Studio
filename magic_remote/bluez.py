"""BlueZ Device1 and Battery1 via the system D-Bus."""
import json
import subprocess
from dataclasses import dataclass
from time import sleep
from uuid import uuid4

from .hid import MODEL, MODEL_ID, address

DEVICE = "org.bluez.Device1"
BATTERY = "org.bluez.Battery1"
ADAPTER = "org.bluez.Adapter1"
MODALIAS = f"bluetooth:v{MODEL_ID[0]:04X}p{MODEL_ID[1]:04X}"


class ConnectionPending(OSError):
    pass


def bus(*args, timeout=5):
    result = subprocess.run(
        ["busctl", "--system", "--json=short", f"--timeout={timeout}s", *args],
        capture_output=True, text=True, timeout=timeout + 1, check=False,
    )
    if result.returncode:
        raise OSError(result.stderr.strip() or "D-Bus poziv nije uspio.")
    return json.loads(result.stdout)["data"] if result.stdout.strip() else None


@dataclass(frozen=True)
class BluetoothDevice:
    path: str
    mac: str
    connected: bool
    battery: int | None
    paired: bool = True


def managed_objects():
    return bus("call", "org.bluez", "/", "org.freedesktop.DBus.ObjectManager",
               "GetManagedObjects")[0]


def known_remotes(mac=None, *, only_paired=False):
    target = address(mac) if mac else None
    objects = managed_objects()
    remotes = {}
    for path, interfaces in sorted(objects.items()):
        device = interfaces.get(DEVICE, {})
        paired = bool(device.get("Paired", {}).get("data", False))
        if not device or (only_paired and not paired):
            continue
        candidate = device["Address"]["data"].upper()
        if target and candidate != target:
            continue
        if (device.get("Name", {}).get("data") != MODEL
                and not device.get("Modalias", {}).get("data", "").upper().startswith(MODALIAS.upper())):
            continue
        battery = interfaces.get(BATTERY, {}).get("Percentage", {}).get("data")
        connected = device.get("Connected", {}).get("data", False)
        adapter = device.get("Adapter", {}).get("data")
        powered = objects.get(adapter, {}).get(ADAPTER, {}).get("Powered", {}).get("data", False)
        priority = (connected, paired, powered)
        previous = remotes.get(candidate)
        if previous is None or priority > previous[0]:
            remotes[candidate] = priority, BluetoothDevice(path, candidate, connected, battery, paired)
    return [device for _, device in remotes.values()]


def connect(device):
    try:
        bus("call", "org.bluez", device.path, DEVICE, "Connect")
    except OSError as exc:
        detail = str(exc).casefold().replace(" ", "")
        if detail.endswith("inprogress"):
            raise ConnectionPending("Bluetooth povezivanje je u toku") from exc
        raise


def paired_remotes(mac=None):
    return known_remotes(mac, only_paired=True)


def scan_adapters(paths):
    from PySide6.QtDBus import QDBus, QDBusConnection, QDBusMessage

    # BlueZ ties a discovery request to its D-Bus client. Keep our connection
    # open across the scan without altering other clients' discovery sessions.
    name = f"lgmrs-discovery-{uuid4().hex}"
    connection = QDBusConnection.connectToBus(QDBusConnection.SystemBus, name)
    started = []
    try:
        for path in paths:
            call = QDBusMessage.createMethodCall("org.bluez", path, ADAPTER, "StartDiscovery")
            if connection.call(call, QDBus.Block, 2000).type() == QDBusMessage.ReplyMessage:
                started.append(path)
        if started:
            sleep(5)
    finally:
        for path in started:
            call = QDBusMessage.createMethodCall("org.bluez", path, ADAPTER, "StopDiscovery")
            connection.call(call, QDBus.Block, 2000)
        QDBusConnection.disconnectFromBus(name)
    return bool(started)


def scan_remotes():
    paths = [path for path, interfaces in managed_objects().items()
             if interfaces.get(ADAPTER, {}).get("Powered", {}).get("data")]
    scanned = bool(paths) and scan_adapters(paths)
    devices = known_remotes()
    if not devices and not scanned:
        raise OSError("Bluetooth pretraga nije završena. Provjeri da li je adapter uključen.")
    return devices


def pair_new_remote(mac):
    candidates = known_remotes(mac)
    if len(candidates) != 1:
        raise ValueError("Odabrani kompatibilni daljinski više nije dostupan.")
    device = candidates[0]
    if not device.paired:
        bus("call", "org.bluez", device.path, DEVICE, "Pair", timeout=12)
