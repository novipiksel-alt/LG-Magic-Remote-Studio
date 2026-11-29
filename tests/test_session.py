from concurrent.futures import Future
from pathlib import Path
from threading import Event

import pytest

from magic_remote import bluez, session
from magic_remote.capture import Capture, summarize
from magic_remote.cli import main
from magic_remote.hid import Report, parse_descriptor
from magic_remote.session import descriptor_fixture


def test_capture_and_analysis(tmp_path, capsys):
    path = tmp_path / "capture.jsonl"
    layouts = parse_descriptor(descriptor_fixture())
    data = bytes.fromhex("fd ae 8a fd 19 ff f5 00 03 00 07 02 77 fd 31 ef 75 00 00 00")
    with Capture(path, layouts) as capture:
        capture.write(Report(50, data), "Mirovanje")
        capture.write(Report(50.01, data), "Mirovanje")
        capture.write(Report(50.02, b"\xf9\x20"))
    groups, channels, sequence = summarize(path, layouts)
    assert groups[(0xFD, 20, "deskriptor 31 B")] == [0, 0.01]
    assert len(channels["Mirovanje"]) == 2
    assert sequence == {0: 1}
    assert main(["analyze", str(path)]) == 0
    assert "10.00 ms" in capsys.readouterr().out
    with pytest.raises(FileExistsError):
        Capture(path, layouts)


def test_bluez_variants(monkeypatch):
    device = {key: {"data": value} for key, value in {
        "Name": "LGE MR15RA", "Paired": True, "Connected": True,
        "Address": "02:00:00:00:00:04",
    }.items()}
    objects = {"/org/bluez/hci0/dev_02_00_00_00_00_04":
               {bluez.DEVICE: device, bluez.BATTERY: {"Percentage": {"data": 63}}}}
    monkeypatch.setattr(bluez, "bus", lambda *_: [objects])
    assert bluez.paired_remotes()[0].battery == 63
    assert bluez.paired_remotes("02:00:00:00:00:05") == []
    device["Paired"]["data"] = False
    assert bluez.paired_remotes() == []


def test_scan_enumerates_every_powered_adapter_and_collapses_duplicate_devices(monkeypatch):
    def properties(**values):
        return {key: {"data": value} for key, value in values.items()}

    adapter_a, adapter_b, disabled = (f"/org/bluez/hci{number}" for number in (3, 8, 10))
    remote_mac = "02:00:00:00:00:04"
    remote = "dev_02_00_00_00_00_04"
    objects = {
        adapter_a: {bluez.ADAPTER: properties(Powered=True)},
        adapter_b: {bluez.ADAPTER: properties(Powered=True)},
        disabled: {bluez.ADAPTER: properties(Powered=False)},
        f"{adapter_a}/{remote}": {bluez.DEVICE: properties(
            Address=remote_mac, Name="LGE MR15RA", Adapter=adapter_a, Paired=True, Connected=False)},
        f"{adapter_b}/{remote}": {bluez.DEVICE: properties(
            Address=remote_mac, Name="LGE MR15RA", Adapter=adapter_b, Paired=True, Connected=True)},
        f"{adapter_b}/dev_02_00_00_00_00_05": {bluez.DEVICE: properties(
            Address="02:00:00:00:00:05", Name="LGE MR20", Adapter=adapter_b,
            Paired=True, Connected=True)},
    }
    scan_paths = []
    monkeypatch.setattr(bluez, "managed_objects", lambda: objects)
    monkeypatch.setattr(bluez, "scan_adapters", lambda paths: scan_paths.extend(paths) or True)
    devices = bluez.scan_remotes()
    assert scan_paths == [adapter_a, adapter_b]
    assert [(device.path, device.mac) for device in devices] == [(f"{adapter_b}/{remote}", remote_mac)]
    assert bluez.paired_remotes(remote_mac) == devices


@pytest.mark.parametrize("message", ("org.bluez.Error.InProgress", "Call failed: In Progress"))
def test_bluez_connect_recognizes_pending(monkeypatch, message):
    def bus(*_args):
        raise OSError(message)

    monkeypatch.setattr(bluez, "bus", bus)
    device = bluez.BluetoothDevice("/device", "02:00:00:00:00:04", False, None)
    with pytest.raises(bluez.ConnectionPending):
        bluez.connect(device)


def test_pending_connection_delays_retries_even_on_manual_request(monkeypatch):
    attempts = []
    stop, request = Event(), Event()
    request.set()
    ticks = iter(range(100))

    class Executor:
        def __init__(self, **_options):
            pass

        def submit(self, _callback, _mac, reconnect):
            attempts.append(reconnect)
            result = Future()
            if len(attempts) == 1:
                result.set_exception(bluez.ConnectionPending("Bluetooth povezivanje je u toku"))
            else:
                result.set_result((None, None))
            return result

        def shutdown(self, **_options):
            pass

    monkeypatch.setattr(session, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(session, "discover", lambda _: [])
    monkeypatch.setattr(session, "ThreadPoolExecutor", Executor)
    for kind, value in session.stream(stop=stop, interval=0, connect_now=request, reconnect=False):
        if kind == "status" and value[0] == "Bluetooth povezivanje je u toku":
            request.set()
        if kind == "idle" and value < 15:
            assert attempts == [True]
        if kind == "idle" and value >= 20:
            stop.set()
    assert attempts == [True, True, False]


def test_raw_capture_excludes_voice_report(tmp_path):
    path = tmp_path / "capture.jsonl"
    with Capture(path, []) as capture:
        capture.write(Report(0, b"\xfe" + bytes(124)))
        assert not capture.counts
    assert path.read_bytes() == b""


def test_stream_recovers_from_eio_and_renumber(monkeypatch):
    seen, closed, status = [], [], []
    stop = Event()
    ticks = iter(range(100))

    class Device:
        mac = "02:00:00:00:00:04"

        def __init__(self, node):
            self.node = Path(node)

        def descriptor(self):
            return descriptor_fixture()

        def connected(self):
            return True

    class Reader:
        def __init__(self, device):
            self.node = device.node.name
            seen.append(self.node)

        def read(self, _):
            if self.node == "hidraw4":
                raise OSError(5, "EIO")
            return Report(10, b"\xf9\x00")

        def close(self):
            closed.append(self.node)

    monkeypatch.setattr(session, "Reader", Reader)
    monkeypatch.setattr(session, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(session, "bluetooth_status", lambda *_: (None, None))
    monkeypatch.setattr(session, "discover", lambda _: [Device("hidraw9" if seen else "hidraw4")])
    for kind, value in session.stream(stop=stop, interval=0):
        if kind == "status":
            status.append(value)
        if kind == "report":
            stop.set()
    assert seen == closed == ["hidraw4", "hidraw9"]
    assert [item[3] for item in status] == [True, False, True]


def test_output_key_ownership_and_scroll():
    pytest.importorskip("evdev")
    from magic_remote.output import VirtualInput, e

    class FakeDevice:
        def __init__(self, *_args, **_kwargs):
            self.events = []

        def write(self, *args):
            self.events.append(args)

        def syn(self):
            self.events.append("syn")

        def close(self):
            self.events.append("close")

    output = VirtualInput(FakeDevice)
    output.button("one", "left", True)
    output.button("two", "left", True)
    output.button("one", "left", False)
    assert output.mouse.events == [(e.EV_KEY, e.BTN_LEFT, 1), "syn"]
    output.button("two", "left", False)
    output.button("wheel", "scroll_down", True)
    output.move(2, -1)
    assert output.mouse.events[2:] == [
        (e.EV_KEY, e.BTN_LEFT, 0), "syn", (e.EV_REL, e.REL_WHEEL, -1), "syn",
        (e.EV_REL, e.REL_X, 2), (e.EV_REL, e.REL_Y, -1), "syn",
    ]
    output.close()
    assert output.keyboard.events == ["close"]


def test_missing_uinput_access_is_reported():
    pytest.importorskip("evdev")
    from magic_remote.output import UInputError, VirtualInput

    def denied(*_args, **_kwargs):
        raise UInputError("permission denied")

    with pytest.raises(OSError, match="/dev/uinput"):
        VirtualInput(denied)
