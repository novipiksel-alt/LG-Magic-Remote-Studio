import struct
from dataclasses import replace

import pytest

from magic_remote.controls import ButtonTracker, Config, MotionSettings, Pointer, calibrate, learn, learn_pulse
from magic_remote.hid import Report


def packets(state, when):
    return [Report(when + step / 100, bytes([0xFD, step * 19, state, 9])) for step in range(5)]


def motion(at, horizontal=20, vertical=-15):
    return Report(at, b"\xfd" + b"\x00" * 4 + struct.pack(">6h", horizontal, vertical, 2, 3, 4, 5) + b"\x00" * 3)


def test_learn_state_and_disarm_after_silence():
    (sig,) = learn([packets(0, 0), packets(32, 1), packets(0, 2), packets(32, 3)])
    assert sig.mask == "00ff00"
    tracker = ButtonTracker({"OK / Wheel": sig})
    assert tracker.update(packets(32, 4)[0]) == []
    assert tracker.update(packets(0, 5)[0]) == []
    assert tracker.update(packets(33, 5.5)[0]) == []
    assert tracker.update(packets(32, 6)[0]) == [("OK / Wheel", True)]
    assert tracker.update(packets(32, 6.1)[0]) == []
    assert tracker.expire(6.4) == []
    assert tracker.expire(6.7) == [("OK / Wheel", False)]
    assert tracker.update(packets(32, 7)[0]) == []
    assert tracker.update(packets(0, 8)[0]) == []
    assert tracker.update(packets(32, 9)[0]) == [("OK / Wheel", True)]
    assert tracker.update(packets(0, 9.1)[0]) == [("OK / Wheel", False)]


def test_learn_requires_reproducible_bits_and_samples():
    assert learn([packets(0, 0)] * 4) == []
    assert learn([packets(0, 0), packets(1, 1), packets(0, 2), packets(2, 3)]) == []
    assert learn([[], [], [], []]) == []


def test_short_pulse_is_exact_and_debounced():
    short = b"\xf9\x10\x00"
    rest = Report(0, b"\xf9\x00\x00")
    (sig,) = learn_pulse([[rest], [Report(1, short)], [rest], [Report(2, short)]])
    assert sig.pulse
    tracker = ButtonTracker({"Wheel ↑": sig})
    assert tracker.update(rest) == []
    assert tracker.update(Report(1, short)) == [("Wheel ↑", True), ("Wheel ↑", False)]
    assert tracker.update(Report(1.1, short)) == []
    assert tracker.update(Report(1.2, b"\xf9\x10")) == []
    assert tracker.update(Report(1.5, short)) == [("Wheel ↑", True), ("Wheel ↑", False)]


def test_calibration_rejects_motion_and_pointer_resets_after_gap():
    samples = [motion(1).channels] * 30
    with pytest.raises(ValueError, match="najmanje 25"):
        calibrate(samples[:5], 0, 1, 4)
    with pytest.raises(ValueError, match="nisu bili mirni"):
        calibrate([*samples, *([motion(1, 500).channels] * 5)], 0, 1, 4)
    bias = calibrate(samples, 0, 1, 4)
    config = MotionSettings(deadzone=4, smoothing=0, sensitivity=10)
    assert Pointer(config).update(motion(1, 120)) == (0, 0)
    pointer = Pointer(replace(config, bias=bias, calibrated=True, invert_x=True))
    assert pointer.update(motion(1)) == (0, 0)
    assert pointer.update(motion(1.01, 22, -13)) == (0, 0)
    x, y = pointer.update(motion(1.02, 120, -115))
    assert x < 0 and y < 0
    assert pointer.update(motion(2, 120)) == (0, 0)


def test_round_trip_configuration(tmp_path):
    path = tmp_path / "space" / "config.json"
    config = Config()
    config.profile.actions["OK / Wheel"] = "left"
    config.signatures["OK / Wheel"], = learn([packets(0, 0), packets(2, 1), packets(0, 2), packets(2, 3)])
    config.save(path)
    assert Config.load(path) == config
    assert path.stat().st_mode & 0o077 == 0
    path.write_text('{"version": 100}')
    with pytest.raises(ValueError):
        Config.load(path)
