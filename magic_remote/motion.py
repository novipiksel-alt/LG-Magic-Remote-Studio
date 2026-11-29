"""Calibration and relative-pointer processing for empirical MR15RA channels."""
from dataclasses import dataclass
from math import copysign, exp, hypot, isfinite, pi, trunc
from statistics import median

MOTION_GUIDE = (
    ("rest", 4, "Položi daljinski vodoravno i ostavi ga potpuno mirno."),
    ("right", 4, "Zakreni daljinski udesno u jednom ravnomjernom potezu, pa ga zadrži."),
    ("left", 4, "Zakreni daljinski ulijevo do početnog položaja, pa ga zadrži."),
    ("down", 4, "Zakreni vrh daljinskog prema dolje u jednom potezu, pa ga zadrži."),
    ("up", 4, "Vrati vrh daljinskog prema gore do početnog položaja, pa ga zadrži."),
)

@dataclass(frozen=True)
class Preset:
    gain: float
    boost: float
    cutoff: float
    beta: float
    noise_margin: float


PRESETS = {
    "precision": Preset(.75, .80, 1.8, .035, 3.2),
    "balanced": Preset(1.05, 1.25, 2.6, .050, 2.9),
    "fast": Preset(1.55, 1.65, 3.5, .065, 2.7),
}
PRESET_NAMES = {"precision": "Precizni", "balanced": "Balansirani", "fast": "Brzi"}
MAX_GAP = .085
MAX_STEP = .030
STATIONARY_TIME = .55


@dataclass
class MotionSettings:
    horizontal: int = 0
    vertical: int = 1
    invert_x: bool = False
    invert_y: bool = False
    sensitivity: float = 1.0
    deadzone: int = 2
    smoothing: float = .35
    bias: tuple = (0.,) * 6
    calibrated: bool = False
    noise: tuple = (1.,) * 6
    preset: str = "balanced"
    guided: bool = False

    def __post_init__(self):
        if (type(self.horizontal) is not int or type(self.vertical) is not int
                or not 0 <= self.horizontal < 6 or not 0 <= self.vertical < 6
                or self.horizontal == self.vertical
                or any(type(value) is not bool for value in
                       (self.invert_x, self.invert_y, self.calibrated, self.guided))
                or not .01 <= self.sensitivity <= 25 or not 0 <= self.deadzone <= 32768
                or not 0 <= self.smoothing <= 1 or self.preset not in PRESETS
                or len(self.bias) != 6 or len(self.noise) != 6
                or not all(isfinite(value) and -32768 <= value < 32768 for value in self.bias)
                or not all(isfinite(value) and .5 <= value <= 32768 for value in self.noise)):
            raise ValueError("Nevažeće Air Mouse postavke.")
        self.bias = tuple(self.bias)
        self.noise = tuple(self.noise)


@dataclass(frozen=True)
class AxisFit:
    axis: int
    invert: bool
    strength: float
    separation: float


def _bounds(values):
    ordered = sorted(values)
    tail = len(ordered) // 20
    return ordered[tail], ordered[-1 - tail]


def measure_rest(samples, axes):
    if len(samples) < 25:
        raise ValueError("Potrebno je najmanje 25 senzorskih paketa za kalibraciju.")
    columns = list(zip(*samples))
    bias = tuple(median(column) for column in columns)
    noise = tuple(max(.5, 1.4826 * median(abs(value - center) for value in column))
                  for column, center in zip(columns, bias))
    for axis in axes:
        column = columns[axis]
        lo, hi = _bounds(column)
        middle = len(column) // 2
        shift = abs(median(column[:middle]) - median(column[middle:]))
        if hi - lo > 24 or shift > 5:
            raise ValueError(f"Kanali nisu bili mirni (C{axis + 1}). Ponovite kalibraciju.")
    return bias, noise


def _phase_response(reports, bias):
    if len(reports) < 25 or reports[-1].at - reports[0].at < .45:
        raise ValueError("Premalo paketa u jednom smjeru. Probudite daljinski i ponovite pokret.")
    start = reports[0].at
    groups = {}
    for report in reports:
        groups.setdefault(int((report.at - start) / .12), []).append(report.channels)
    bins = [tuple(median(column) - center for column, center in zip(zip(*values), bias))
            for values in groups.values() if len(values) >= 3]
    tail = [r.channels for r in reports if r.at >= reports[-1].at - .65]
    if len(bins) < 4 or len(tail) < 8:
        raise ValueError("Nema dovoljno uzoraka pokreta i zadržavanja položaja.")
    settled = [abs(median(column) - center) for column, center in zip(zip(*tail), bias)]
    peaks = []
    for column in zip(*bins):
        ordered = sorted(column)
        peaks.append((max(0, median(ordered[-3:])), max(0, -median(ordered[:3]))))
    return peaks, settled


def _identify_axis(outward, returning, bias, noise):
    first, first_tail = _phase_response(outward, bias)
    second, second_tail = _phase_response(returning, bias)
    candidates = []
    for axis, ((positive, negative), (back_positive, back_negative)) in enumerate(zip(first, second)):
        forward = min(positive, back_negative)
        inverted = min(negative, back_positive)
        invert = inverted > forward
        strength = max(forward, inverted)
        if strength < max(12., 7 * noise[axis]):
            continue
        opposite = max(positive, back_negative) if invert else max(negative, back_positive)
        if strength < 1.25 * opposite:
            continue
        settled = max(first_tail[axis], second_tail[axis])
        if settled > max(5 * noise[axis], .18 * strength):
            continue
        candidates.append((strength, axis, invert))
    candidates.sort(reverse=True)
    if not candidates:
        raise ValueError("Nema jasnog odgovora u oba smjera. Zakrenite samo po traženoj osi i zadržite položaj.")
    strength, axis, invert = candidates[0]
    runner = candidates[1][0] if len(candidates) > 1 else max(noise[axis], 1.)
    separation = strength / runner
    if separation < 1.3:
        raise ValueError("Dva kanala slično reaguju. Ponovite čist zakret po jednoj osi.")
    return AxisFit(axis, invert, strength, separation)


def identify_axes(phases):
    samples = {name: [r for r in phases.get(name, ()) if r.channels is not None]
               for name, _, _ in MOTION_GUIDE}
    bias, noise = measure_rest([r.channels for r in samples["rest"]], ())
    horizontal = _identify_axis(samples["right"], samples["left"], bias, noise)
    vertical = _identify_axis(samples["down"], samples["up"], bias, noise)
    if horizontal.axis == vertical.axis:
        raise ValueError("Isti kanal je izabran za obje ose. Ponovite sa odvojenim zakretima.")
    measure_rest([r.channels for r in samples["rest"]], (horizontal.axis, vertical.axis))
    return horizontal, vertical, bias, noise


def _alpha(cutoff, elapsed):
    value = 2 * pi * cutoff * elapsed
    return value / (1 + value)


class OneEuro:
    def reset(self):
        self.previous = None
        self.value = self.derivative = 0.

    def __init__(self):
        self.reset()

    def update(self, value, elapsed, cutoff, beta):
        previous = self.previous
        self.previous = value
        if previous is None:
            self.value = value
            return value
        derivative = (value - previous) / max(.001, elapsed)
        self.derivative += _alpha(1.2, elapsed) * (derivative - self.derivative)
        self.value += _alpha(min(32., cutoff + beta * abs(self.derivative)), elapsed) * (value - self.value)
        return self.value


class Pointer:
    def __init__(self, settings):
        self.settings = settings
        self.preset = PRESETS[settings.preset]
        self.axes = (settings.horizontal, settings.vertical)
        self.bias = [settings.bias[axis] for axis in self.axes]
        self.noise = [settings.noise[axis] for axis in self.axes]
        self.filters = (OneEuro(), OneEuro())
        self.gaps = self.counter_gaps = 0
        self.reset()

    @property
    def deadzones(self):
        return tuple(max(.5, self.settings.deadzone, self.preset.noise_margin * noise)
                     for noise in self.noise)

    def reset(self):
        self.at = self.sequence = self.quiet_since = None
        self.stationary = False
        self.previous = None
        self._reset_motion()

    def _reset_motion(self):
        for filt in self.filters:
            filt.reset()
        self.remainder = [0., 0.]
        self.velocity = None

    def pause(self, now):
        if self.at is not None and now - self.at > MAX_GAP:
            self.gaps += 1
            self.reset()

    def _stationary(self, sample, elapsed, at):
        quiet = self.previous is not None and all(
            abs(value - bias) <= min(zone, noise * 2.7 + .8)
            and abs(value - previous) <= noise * 3.5 + 1.
            and abs(value - self.settings.bias[axis]) <= noise * 4. + 3.
            for value, previous, bias, noise, zone, axis in zip(
                sample, self.previous, self.bias, self.noise, self.deadzones, self.axes
            )
        )
        self.previous = sample
        if not quiet:
            self.quiet_since = None
            self.stationary = False
            return
        if self.quiet_since is None:
            self.quiet_since = at
        self.stationary = at - self.quiet_since >= STATIONARY_TIME
        if self.stationary:
            for index, axis in enumerate(self.axes):
                base, noise = self.settings.bias[axis], self.settings.noise[axis]
                error = sample[index] - self.bias[index]
                limit = min(12., noise * 3. + 1.)
                estimated = self.bias[index] + (1 - exp(-elapsed / 8.)) * error
                self.bias[index] = max(base - limit, min(base + limit, estimated))
                measured = self.noise[index] + (1 - exp(-elapsed / 12.)) * (1.25 * abs(error) - self.noise[index])
                self.noise[index] = max(.5, .8 * noise, min(1.35 * noise, measured))

    def update(self, report):
        if not self.settings.calibrated or report.channels is None:
            return 0, 0
        elapsed = 0. if self.at is None else report.at - self.at
        sequence = report.sequence_candidate
        if self.sequence is not None and sequence is not None and 1 < (sequence - self.sequence) % 256 < 128:
            self.counter_gaps += 1
        self.sequence = sequence
        if self.at is None or elapsed <= 0 or elapsed > MAX_GAP:
            if elapsed > MAX_GAP:
                self.gaps += 1
            self.reset()
            self.at, self.sequence = report.at, sequence
            return 0, 0
        self.at = report.at
        step = min(elapsed, MAX_STEP)
        sample = tuple(report.channels[axis] for axis in self.axes)
        self._stationary(sample, step, report.at)
        values = [copysign(max(0., abs(value - bias) - zone), value - bias)
                  for value, bias, zone in zip(sample, self.bias, self.deadzones)]
        if self.stationary or not any(values):
            self._reset_motion()
            return 0, 0
        smooth = self.settings.smoothing
        velocity = [
            direction * filt.update(value, step, self.preset.cutoff * (1.45 - smooth),
                                    self.preset.beta * (1.25 - .65 * smooth))
            for direction, filt, value in zip(
                (-1 if self.settings.invert_x else 1, -1 if self.settings.invert_y else 1),
                self.filters, values
            )
        ]
        speed = hypot(*velocity)
        speed_sq = speed * speed
        gain = self.settings.sensitivity * self.preset.gain * (
            1. + self.preset.boost * speed_sq / (speed_sq + 220.**2)
        )
        rates = [value * gain for value in velocity]
        previous = self.velocity if self.velocity is not None else rates
        self.velocity = rates
        result = []
        for index, (before, after) in enumerate(zip(previous, rates)):
            movement = (before + after) * .5 * step
            pixels = max(-90., min(90., movement)) + self.remainder[index]
            integral = trunc(pixels)
            self.remainder[index] = pixels - integral
            result.append(integral)
        return tuple(result)
