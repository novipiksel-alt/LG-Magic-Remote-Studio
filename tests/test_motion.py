from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path
from struct import pack

import pytest

from magic_remote.capture import read_capture
from magic_remote.hid import Report
from magic_remote.motion import MotionSettings, Pointer, identify_axes

FIXTURE = Path(__file__).parent / "fixtures/mr15ra-guided.jsonl.gz"


@pytest.fixture(scope="module")
def phases():
    result = defaultdict(list)
    for report, label in read_capture(FIXTURE):
        result[label].append(report)
    return result


def fitted(phases):
    x, y, bias, noise = identify_axes(phases)
    return MotionSettings(horizontal=x.axis, vertical=y.axis, invert_x=x.invert,
                          invert_y=y.invert, bias=bias, noise=noise, calibrated=True, guided=True)


def convert(reports, settings):
    pointer = Pointer(settings)
    positions = [pointer.update(report) for report in reports]
    return tuple(map(sum, zip(*positions))), positions, pointer


def test_guided_physical_replay(phases):
    settings = fitted(phases)
    assert (settings.horizontal, settings.vertical, settings.invert_x, settings.invert_y) == (2, 0, False, False)
    assert (settings.bias[2], settings.bias[0]) == (2, -4)
    assert settings.noise[2] == .5 and settings.noise[0] < 1.5
    for preset in ("precision", "balanced", "fast"):
        active = replace(settings, preset=preset)
        total, samples, pointer = convert(phases["rest"], active)
        assert total == (0, 0) and set(samples) == {(0, 0)}
        assert pointer.bias != [active.bias[axis] for axis in pointer.axes]
        right, _, _ = convert(phases["right"], active)
        left, _, _ = convert(phases["left"], active)
        down, _, _ = convert(phases["down"], active)
        up, _, _ = convert(phases["up"], active)
        assert right[0] > 100 and abs(right[1]) < right[0] / 10
        assert left[0] < -100 and abs(left[1]) < abs(left[0]) / 10
        assert down[1] > 100 and up[1] < -100

    magnitudes = [convert(phases["right"], replace(settings, preset=preset))[0][0]
                  for preset in ("precision", "balanced", "fast")]
    assert magnitudes == sorted(set(magnitudes))


def test_real_capture_gap_reset_and_number_progression(phases):
    reports = sorted((report for phase in phases.values() for report in phase), key=lambda report: report.at)
    settings = fitted(phases)
    _, movements, pointer = convert(reports, settings)
    long_gap_indices = [index for index in range(1, len(reports))
                        if reports[index].at - reports[index - 1].at > .085]
    assert len(long_gap_indices) > 5
    assert all(movements[index] == (0, 0) for index in long_gap_indices)
    assert pointer.gaps == len(long_gap_indices)
    deltas = Counter((b.sequence_candidate - a.sequence_candidate) % 256 for a, b in zip(reports, reports[1:]))
    assert deltas[1] > .92 * (len(reports) - 1)
    assert pointer.counter_gaps > 350


def test_guided_rejects_missing_or_ambiguous_direction(phases):
    with pytest.raises(ValueError, match="Premalo paketa"):
        identify_axes({**phases, "right": []})
    with pytest.raises(ValueError, match="Nema jasnog odgovora"):
        identify_axes({**phases, "left": phases["right"]})


def packet(at, x, y, sequence):
    return Report(at, b"\xfd\x00" + bytes([sequence & 255]) + b"\xfd\x18"
                  + pack(">6h", x, y, 0, 0, 0, 0) + b"\x00" * 3)


def test_subpixels_timestamps_and_bounded_gap_catchup():
    settings = MotionSettings(calibrated=True, deadzone=0, sensitivity=.2, preset="precision")
    pointer = Pointer(settings)
    uniform = [pointer.update(packet(i * .010, 16, 0, i)) for i in range(80)]
    assert uniform[0] == (0, 0) and sum(x for x, _ in uniform) == 1
    pointer.reset()
    irregular = [pointer.update(packet(i * .010 + (.002 if i % 2 else 0), 16, 0, i))
                 for i in range(80) if i not in {6, 7, 10, 33, 34, 61}]
    assert sum(x for x, _ in irregular) == sum(x for x, _ in uniform)
    fast = Pointer(replace(settings, sensitivity=1))
    fast.update(packet(0, 200, 0, 0))
    step = fast.update(packet(.011, 200, 0, 1))[0]
    gap_step = fast.update(packet(.072, 200, 0, 7))[0]
    assert step < gap_step < step * 5
    assert fast.update(packet(.5, 10000, 0, 100)) == (0, 0)


def test_bias_adapts_only_with_confirmed_stationary_signal():
    pointer = Pointer(MotionSettings(calibrated=True, deadzone=4))
    for i in range(45):
        assert pointer.update(packet(i / 100, 2, 0, i)) == (0, 0)
    assert pointer.bias == [0, 0] and not pointer.stationary
    for i in range(45, 1045):
        assert pointer.update(packet(i / 100, 2, 0, i)) == (0, 0)
    assert pointer.stationary and .8 < pointer.bias[0] < 2
    adapted = pointer.bias.copy()
    for i in range(1045, 1200):
        pointer.update(packet(i / 100, 10, 0, i))
    assert pointer.bias == adapted and not pointer.stationary
