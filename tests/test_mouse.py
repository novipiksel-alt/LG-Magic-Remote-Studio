from pathlib import Path
from struct import pack

import pytest

from magic_remote.capture import read_capture
from magic_remote.controls import Config, Signature
from magic_remote.hid import Report
from magic_remote.motion import Pointer
from magic_remote.session import Engine


class Sink:
    def __init__(self):
        self.events = []

    def button(self, source, action, down):
        if action != "none":
            self.events.append((action, down))

    def scroll(self, delta):
        self.events.append(("wheel", delta))

    def move(self, *delta):
        if any(delta):
            self.events.append(("motion", delta))


def report(at, code=0, wheel=0, seq=0, gyro=0, mode=1):
    return Report(at, bytes((0xFD, 0, seq, 0xFC | mode, 0x19)) +
                  pack(">6hHb", gyro, 0, 0, 0, 0, 0, code, wheel))


def engine(config=None):
    e = Engine(config or Config())
    e.output = Sink()
    e.actions_enabled = True
    return e


def feed(e, *samples, motion=False):
    for sample in samples:
        e.consume("report", sample, motion=motion)


def test_ok_is_immediate_left_button_double_click_and_drag():
    config = Config()
    config.profile.motion.calibrated = True
    e = engine(config)
    feed(e, report(1), report(1.02, 0x8044))
    assert e.output.events == [("left", True)]
    feed(e, report(1.08), report(1.15, 0x8044), report(1.21))
    assert e.output.events == [("left", True), ("left", False)] * 2
    e.output.events.clear()
    feed(e, report(1.3), report(1.31, 0x8044, gyro=200),
         report(1.32, 0x8044, gyro=200), report(1.33), motion=True)
    assert e.output.events[0] == ("left", True)
    assert any(name == "motion" for name, _ in e.output.events[1:-1])
    assert e.output.events.count(("left", True)) == 1
    assert e.output.events.count(("left", False)) == 1


def test_default_navigation_wheel_volume_zoom_and_red():
    e = engine()
    feed(e, report(1), report(1.01, 0x8007), report(1.02, 0x8006),
         report(1.03, 0x8002), report(1.04, 0x8003), report(1.05, 0x8000),
         report(1.06, 0x8001), report(1.07, 0x8009), report(1.08, 0x8072),
         report(1.09, 0x8072, 3, 42), report(1.10, 0x8072, 3, 42),
         report(1.11, 0x8072, -2, 43), report(1.12))
    actions = [("browser_back", True), ("browser_back", False), ("right", True),
               ("right", False), ("volume_up", True), ("volume_up", False),
               ("volume_down", True), ("volume_down", False), ("zoom_in", True),
               ("zoom_in", False), ("zoom_out", True), ("zoom_out", False),
               ("mute", True), ("mute", False), ("wheel", 3), ("wheel", -2)]
    assert e.output.events == actions
    assert e.take_air_toggle()
    assert not e.take_air_toggle()
    feed(e, report(1.13, 0x8072))
    assert e.take_air_toggle()


@pytest.mark.parametrize("code,action", [(0x8002, "volume_up"), (0x8003, "volume_down"),
                                        (0x8000, "zoom_in"), (0x8001, "zoom_out")])
def test_volume_and_zoom_repeat_only_while_held(code, action):
    e = engine()
    feed(e, report(0), *(report(i / 100, code) for i in range(1, 71)), report(.71))
    assert e.output.events == [(action, True), (action, False)] * 4
    e.consume("idle", 2)
    assert len(e.output.events) == 8


@pytest.mark.parametrize("event", ["idle", "disconnect"])
def test_disconnect_releases_drag_and_does_not_rearm_held_button(event):
    e = engine()
    feed(e, report(0), report(.1, 0x8044))
    if event == "idle":
        e.consume("idle", .6)
    else:
        e.consume("status", ("prekinuto", None, None, False))
    feed(e, report(.7, 0x8044), report(.8))
    assert e.output.events == [("left", True), ("left", False)]
    feed(e, report(.9, 0x8044))
    assert e.output.events[-1] == ("left", True)


def test_profile_override_and_learned_signature_have_priority(tmp_path):
    config = Config()
    config.profile.actions = {"OK / Wheel": "right", "Wheel ↑": "none"}
    config.signatures["OK / Wheel"] = Signature(
        0xFD, "00"*16 + "ffff00", "00"*19, "00"*16 + "900100"
    )
    path = tmp_path / "config.json"
    config.save(path)
    e = engine(Config.load(path))
    feed(e, report(1), report(1.01, 0x8044), report(1.02), report(1.03, 0x9001),
         report(1.04), report(1.05, 0, 1))
    assert e.output.events == [("right", True), ("right", False)]


def test_motion_capture_has_three_native_ok_clicks():
    e = engine()
    capture = Path(__file__).parent / "fixtures/mr15ra-button-pulses.jsonl.gz"
    feed(e, *(packet for packet, _ in read_capture(capture)))
    assert e.output.events == [("left", True), ("left", False)] * 3


def test_zoom_chord_has_balanced_ctrl_and_plus_minus():
    pytest.importorskip("evdev")
    from magic_remote.output import VirtualInput, e

    class Device:
        def __init__(self, capabilities, **_):
            self.capabilities = capabilities
            self.events = []

        def write(self, *values):
            self.events.append(values)

        def syn(self):
            self.events.append("syn")

    output = VirtualInput(Device)
    for action, code in (("zoom_in", e.KEY_KPPLUS), ("zoom_out", e.KEY_KPMINUS)):
        output.keyboard.events.clear()
        assert code in output.keyboard.capabilities[e.EV_KEY]
        output.button("page", action, True)
        output.button("page", action, False)
        assert output.keyboard.events == [
            (e.EV_KEY, e.KEY_LEFTCTRL, 1), (e.EV_KEY, code, 1), "syn",
            (e.EV_KEY, code, 0), (e.EV_KEY, e.KEY_LEFTCTRL, 0), "syn",
        ]


def test_guided_hardware_capture_maps_buttons_and_both_wheel_directions():
    path = Path(__file__).parent / "fixtures/mr15ra-mouse-guided.jsonl.gz"
    e = engine()
    feed(e, *(packet for packet, _ in read_capture(path)))
    events = set(e.output.events)
    for action in ("left", "right", "browser_back", "volume_up", "volume_down",
                   "zoom_in", "zoom_out", "mute"):
        assert {(action, True), (action, False)} <= events
    assert sum(n for action, n in e.output.events if action == "wheel" and n > 0) == 3
    assert sum(n for action, n in e.output.events if action == "wheel" and n < 0) == -3
    assert not e.held_actions.held


def test_real_red_press_edges_and_motion_between_drag_edges():
    config = Config()
    config.profile.motion.horizontal = 2
    config.profile.motion.vertical = 0
    config.profile.motion.bias = (-4, 4, 2, 70, -417, -4295)
    config.profile.motion.calibrated = True
    e = engine(config)
    fixture = Path(__file__).parent / "fixtures/mr15ra-red-drag.jsonl.gz"
    toggles = 0
    for packet, phase in read_capture(fixture):
        e.consume("report", packet, motion=phase == "drag")
        toggles += e.take_air_toggle()
    assert toggles == 2
    events = e.output.events
    starts = [index for index, item in enumerate(events) if item == ("left", True)]
    ends = [index for index, item in enumerate(events) if item == ("left", False)]
    assert len(starts) == len(ends) == 2
    for start, end in zip(starts, ends):
        assert start < end
        assert any(action == "motion" for action, _ in events[start+1:end])
    assert not e.held_actions.held


def test_stateful_power_toggles_once_with_actions_off_and_suppresses_motion():
    config = Config()
    config.profile.motion.calibrated = True
    config.profile.actions["Power"] = "KEY_F1"
    # Example distinct Power binding for a remote exposing a stateful report.
    config.signatures["Power"] = Signature(0xF9, "ff", "00", "38")
    e = engine(config)
    e.actions_enabled = False
    feed(e, Report(1, b"\xf9\x00"), Report(1.01, b"\xf9\x38"))
    assert e.activation_button == "Power" and e.take_air_toggle()
    for index in range(2, 90):
        at = 1 + index / 100
        if index < 20:
            feed(e, Report(at, b"\xf9\x38"))
        feed(e, report(at, gyro=300), motion=True)
    assert e.control_down and not e.output.events and not e.take_air_toggle()
    feed(e, Report(1.9, b"\xf9\x00"), report(1.91, gyro=300), motion=True)
    assert not e.control_down and not e.output.events
    feed(e, report(1.92, gyro=300), motion=True)
    assert e.output.events and not e.take_air_toggle()
    feed(e, Report(1.93, b"\xf9\x38"))
    assert e.take_air_toggle()
    e.consume("status", ("prekid", None, None, False))
    assert not e.control_down and e.pointer.at is None and not e.take_air_toggle()


@pytest.mark.parametrize("code", ("8000", "803f"))
def test_ambiguous_power_signatures_leave_red_as_fallback(code):
    config = Config()
    config.profile.activation_button = "Power"
    config.signatures["Power"] = Signature(0xFD, "00"*16 + "ffff00", "00"*19, "00"*16 + code + "00")
    e = engine(config)
    feed(e, report(1), report(1.01, int(code, 16)))
    assert e.activation_button == "Red" and not e.take_air_toggle()
    if code == "8000":
        assert ("zoom_in", True) in e.output.events


def test_power_capture_reproduces_old_drift_and_never_outputs_frozen_samples():
    config = Config()
    config.profile.motion.horizontal = 2
    config.profile.motion.vertical = 0
    config.profile.motion.bias = (-4, 4, 2, 75, -406, -4296)
    config.profile.motion.calibrated = True
    e = engine(config)
    old = Pointer(config.profile.motion)
    frozen = []
    path = Path(__file__).parent / "fixtures/mr15ra-power.jsonl.gz"
    for packet, _ in read_capture(path):
        e.output.events.clear()
        e.consume("report", packet, motion=True)
        old_delta = old.update(packet)
        if not packet.live_motion:
            frozen.append(old_delta)
            assert not e.output.events and e.pointer.at is None
        assert not e.take_air_toggle()
    assert len(frozen) > 70 and any(x or y for x, y in frozen)


def test_activation_zero_check_and_invalid_samples():
    config = Config()
    config.profile.motion.calibrated = True
    e = engine(config)
    motion = e.motion
    motion.reset(check_rest=True)
    # A spike can spoil the zero check but must never become the new bias.
    for index in range(31):
        assert motion.update(report(index / 100, gyro=30 if index % 2 else 0)) == (0, 0)
    assert e.pointer.bias == [0., 0.]
    motion.reset(check_rest=True)
    for index in range(38):
        assert motion.update(report(2 + index / 100, gyro=2)) == (0, 0)
    assert e.pointer.bias == [2., 0.] and config.profile.motion.bias == (0.,) * 6
    assert motion.update(report(2.2, gyro=300)) == (0, 0)
    assert motion.update(report(2.4, gyro=300), now=3.) == (0, 0)
    assert motion.update(report(3., gyro=300, mode=2)) == (0, 0)
    assert motion.update(report(3.01, gyro=300)) == (0, 0)
    assert motion.update(report(3.02, gyro=300))[0] > 0


def test_blocked_switch_never_leaks_after_radar_finishes():
    e = engine()
    e.consume("report", report(1), blocked=True)
    e.consume("report", report(1.01, 0x8072), blocked=True)
    feed(e, report(1.02, 0x8072))
    assert e.control_down and not e.take_air_toggle()
    feed(e, report(1.03), report(1.04, 0x8072))
    assert e.take_air_toggle()
