from struct import pack

import pytest

from magic_remote.controls import Config, Profile, Signature
from magic_remote.hid import Layout, Report
from magic_remote.motion import MotionSettings
from magic_remote.radar import DIRECTIONS, Fit, RadarSession, compatible_descriptor, displacement, fit_radar, goal


def packet(at, values=(0, 0, 0, 0, 0, -4096), *, ok=False):
    return Report(at, b"\xfd\x00" + bytes([round(at * 100) % 256]) + b"\xfd\x18"
                  + pack(">6h", *values) + (b"\x80\x44" if ok else b"\x00\x00") + b"\x00")


class Generator:
    def __init__(self, x=0, y=1, sx=1, sy=1):
        self.x, self.y, self.sx, self.sy = x, y, sx, sy
        self.tick = 0

    def batch(self, length, vx=0, vy=0):
        for _ in range(length):
            self.tick += 1
            raw = [0, 0, 0, 0, 0, -4096]
            raw[self.x] += vx * self.sx
            raw[self.y] += vy * self.sy
            yield packet(self.tick / 100, raw)

    def movement(self, vx, vy):
        yield from self.batch(20)
        yield from self.batch(65, vx*140, vy*140)
        yield from self.batch(130)


@pytest.mark.parametrize("x,y,sx,sy", [(0, 1, 1, 1), (2, 0, -1, -1), (1, 0, 1, -1)])
def test_fits_normal_swapped_and_inverted_channels(x, y, sx, sy):
    sensor = Generator(x, y, sx, sy)
    base = MotionSettings(sensitivity=2.5, deadzone=11, preset="precision")
    phases = {"rest": list(sensor.batch(170))}
    for name, _, vx, vy in DIRECTIONS:
        phases[name] = list(sensor.movement(vx, vy))
    result = fit_radar(base, phases)
    fit = result.settings
    assert (fit.horizontal, fit.vertical, fit.invert_x, fit.invert_y) == (x, y, sx < 0, sy < 0)
    assert result.drift == result.cross_x == result.cross_y == 0
    assert fit.guided and fit.calibrated and fit.deadzone == 2
    dx, dy = displacement(fit, phases["right"])
    assert 100 < dx < 190 and dy == 0
    assert base.sensitivity == 2.5 and base.deadzone == 11 and not base.calibrated
    assert fit.preset == base.preset


def test_sampling_accepts_stable_end_and_requires_all_eight_directions():
    sensor = Generator(2, 0, 1, -1)
    model = RadarSession(MotionSettings())
    for report in sensor.batch(160):
        model.feed(report)
    assert model.stage == "learn"
    for index, (_, _, x, y) in enumerate(DIRECTIONS):
        assert model.stage == "learn" and model.target == index
        for report in sensor.movement(x, y):
            if model.feed(report) == "sample":
                break
        assert model.stage == "return"
        for report in sensor.movement(-x, -y):
            model.feed(report)
            if model.stage != "return":
                break
    assert model.stage == "verify" and model.index == 0
    assert model.progress == 9 and model.fit.settings.horizontal == 2
    assert model.fit.settings.invert_y


def verification():
    from magic_remote.motion import Pointer

    model = RadarSession(MotionSettings())
    settings = MotionSettings(calibrated=True, bias=(0, 0, 0, 0, 0, -4096))
    model.fit = Fit(settings, 0, 0, 0)
    model.pointer = Pointer(settings)
    model._step("verify")
    return model


def test_dwell_cannot_bridge_gap_and_ok_has_to_be_inside():
    model = verification()
    assert model.feed(packet(1, ok=True)) is None  # centralni OK izvan cilja
    model.cursor = goal(0)
    assert model.feed(packet(1.01)) is None
    for i in range(1, 70):
        assert model.feed(packet(1.01 + i / 100)) is None
    assert model.feed(packet(2.1)) is None  # prethodno zadržavanje se odbacuje
    for i in range(1, 80):
        assert model.feed(packet(2.1 + i / 100)) is None
    assert model.feed(packet(2.91)) == "hit"
    assert not model.hits[0].manual

    model._step("verify")
    model.cursor = goal(1)
    assert model.feed(packet(3.10, ok=True)) == "hit"
    assert model.hits[-1].manual


def test_pause_and_repeat_do_not_carry_stale_progress():
    model = verification()
    model.cursor = goal(0)
    model.feed(packet(1))
    model.pause()
    assert model.feed(packet(2, ok=True)) is None
    model.pause()
    assert model.cursor == (0, 0) and not model.inside and not model.hits


def test_verification_ends_only_after_eight_targets():
    model = verification()
    for index in range(8):
        model._step("verify")
        model.cursor = goal(index)
        assert model.feed(packet(2 + index, ok=True)) == "hit"
        assert model.stage == ("complete" if index == 7 else "return")
    assert len(model.hits) == 8 and model.quality == 95


def test_descriptor_and_profile_device_signatures_are_isolated(tmp_path):
    assert compatible_descriptor([Layout("Input", 0xF9, 240), Layout("Input", 0xFD, 240)])
    assert not compatible_descriptor([Layout("Input", 0xFD, 160)])
    config = Config()
    old = "Default"
    code = Signature(0xFA, "ff", "00", "02")
    config.profiles[old] = Profile(device_mac="02:00:00:00:00:01", signatures={"Back": code},
                                   actions={"Back": "left"})
    config.profiles["Dodatni"] = Profile(device_mac="02:00:00:00:00:02", signatures={},
                                         actions={"Back": "right"}, activation_button="Mute")
    config.active = "Dodatni"
    config.previous_profile = old
    file = tmp_path / "config.json"
    config.save(file)
    restored = Config.load(file)
    assert restored.target_mac == "02:00:00:00:00:02"
    assert restored.button_signatures == {} and restored.previous_profile == old
    assert restored.profile.actions == {"Back": "right"} and restored.profile.activation_button == "Mute"
    restored.active = old
    assert restored.target_mac == "02:00:00:00:00:01"
    assert restored.button_signatures == {"Back": code}
    assert restored.profile.actions == {"Back": "left"} and restored.profile.activation_button is None


def test_registration_filters_unknown_models_and_never_pairs_a_paired_device(monkeypatch):
    from magic_remote import bluez

    def data(address, name, paired):
        return {bluez.DEVICE: {key: {"data": value} for key, value in (
            ("Address", address), ("Name", name), ("Paired", paired), ("Connected", False)
        )}}

    calls = []
    new = "/org/bluez/hci7/dev_02_00_00_00_00_02"
    paired = "/org/bluez/hci3/dev_02_00_00_00_00_03"
    devices = {new: data("02:00:00:00:00:02", "LGE MR15RA", False),
               paired: data("02:00:00:00:00:03", "LGE MR15RA", True),
               "/foreign": data("02:00:00:00:00:04", "Nepodržan uređaj", False)}

    def bus(*args, **kwargs):
        if args[-1] == "GetManagedObjects":
            return [devices]
        calls.append(args)

    monkeypatch.setattr(bluez, "bus", bus)
    assert {candidate.path for candidate in bluez.known_remotes()} == {new, paired}
    assert [candidate.path for candidate in bluez.paired_remotes()] == [paired]
    bluez.pair_new_remote("02:00:00:00:00:03")
    assert not calls
    bluez.pair_new_remote("02:00:00:00:00:02")
    assert calls == [("call", "org.bluez", new, bluez.DEVICE, "Pair")]
    with pytest.raises(ValueError):
        bluez.pair_new_remote("02:00:00:00:00:04")


def test_calibrated_profile_starts_at_center_and_moves_directly_from_hid():
    settings = MotionSettings(horizontal=2, vertical=0, calibrated=True,
                              bias=(0, 0, 0, 0, 0, -4096))
    model = RadarSession(settings)
    assert model.stage == "verify" and model.target == 0 and model.cursor == (0, 0)
    assert model.total == 8 and model.instruction.startswith("SNIMAM")
    for report in Generator(2, 0).batch(25, vy=-250):
        model.feed(report)
    assert model.cursor[1] < -30
    assert model.cursor[0] == 0 and len(model.trail) > 1
    assert model.fit.settings == settings and not model.phases


def test_uncalibrated_profile_collects_before_starting_the_internal_pointer():
    model = RadarSession(MotionSettings())
    assert model.stage == "rest" and model.pointer is None and model.total == 17
