"""Radarska kalibracija i verifikacija bez izlaza na sistemski miš."""
from collections import deque
from dataclasses import dataclass, replace
from math import ceil, hypot, sqrt
from statistics import mean, median

from .motion import MotionSettings, Pointer, identify_axes, measure_rest

DIRECTIONS = (
    ("up", "gornjoj tački", 0, -1), ("down", "donjoj tački", 0, 1),
    ("left", "lijevoj tački", -1, 0), ("right", "desnoj tački", 1, 0),
    ("up_left", "gornjoj lijevoj tački", -1, -1),
    ("up_right", "gornjoj desnoj tački", 1, -1),
    ("down_left", "donjoj lijevoj tački", -1, 1),
    ("down_right", "donjoj desnoj tački", 1, 1),
)
RADIUS = 150
HIT_RADIUS = 23
HOLD = .8
MAX_VERIFY_GAP = .14


def compatible_descriptor(layouts):
    declared = {(item.kind, item.report_id, item.bits) for item in layouts}
    return {("Input", 0xFD, 240), ("Input", 0xF9, 240)} <= declared


def goal(index):
    _, _, x, y = DIRECTIONS[index]
    scale = RADIUS / hypot(x, y)
    return x * scale, y * scale


@dataclass(frozen=True)
class Fit:
    settings: MotionSettings
    cross_x: float | None = None
    cross_y: float | None = None
    drift: float | None = None


def displacement(settings, reports):
    pointer = Pointer(settings)
    x = y = 0
    for report in reports:
        dx, dy = pointer.update(report)
        x += dx
        y += dy
    return x, y


def fit_radar(base, phases):
    horizontal, vertical, bias, noise = identify_axes(phases)
    floor = min(32, ceil(2.4 * max(noise[horizontal.axis], noise[vertical.axis])))
    settings = replace(
        base, horizontal=horizontal.axis, vertical=vertical.axis,
        invert_x=horizontal.invert, invert_y=vertical.invert, bias=bias, noise=noise,
        calibrated=True, guided=True, deadzone=floor, sensitivity=1.,
    )
    projections = []
    cross_x, cross_y = [], []
    for name, title, x, y in DIRECTIONS:
        motion = phases.get(name, ())
        if len(motion) < 25:
            raise ValueError(f"Nedostaje dovoljno uzoraka prema {title}.")
        dx, dy = displacement(settings, motion)
        primary = (dx * x + dy * y) / hypot(x, y)
        if primary < 4 or (x and y and min(dx * x, dy * y) < max(2, primary * .12)):
            raise ValueError(f"Pokret prema {title} nije dovoljno jasan.")
        projections.append(primary)
        if y == 0:
            cross_x.append(abs(dy) / primary)
        if x == 0:
            cross_y.append(abs(dx) / primary)
    settings = replace(settings, sensitivity=round(max(.15, min(8., RADIUS / median(projections))), 3))
    rest = phases["rest"]
    px, py = displacement(settings, rest)
    return Fit(settings, mean(cross_x), mean(cross_y), hypot(px, py) / max(.01, rest[-1].at - rest[0].at))


@dataclass(frozen=True)
class Hit:
    error: float
    jitter: float
    seconds: float
    manual: bool


class RadarSession:
    def __init__(self, base):
        self.base = base
        self.phases = {}
        self.hits = []
        self.fit = Fit(base) if base.calibrated else None
        self.pointer = Pointer(base) if self.fit else None
        self.noise = base.noise
        self.index = 0
        self.paused = False
        self._step("verify" if self.fit else "rest")

    def _step(self, stage):
        self.stage = stage
        self.started = self.last_at = None
        self.samples = []
        self.recent = deque()
        self.anchor = None
        self.moved = None
        self.above = 0
        self.inside = []
        self.ok = False
        self.notice = ""
        self.cursor = (0., 0.)
        self.trail = deque(maxlen=100)
        if self.pointer:
            self.pointer.reset()

    def interrupt(self, message):
        if self.stage not in ("failed", "complete"):
            self.paused = True
            self.notice = message

    def pause(self):
        self.paused = not self.paused
        if not self.paused:
            self.repeat()

    def repeat(self):
        if self.stage == "failed":
            self.__init__(self.base)
        else:
            self._step(self.stage)

    @property
    def elapsed(self):
        return self.last_at - self.started if self.last_at is not None else 0.

    @property
    def progress(self):
        return len(self.phases) + len(self.hits)

    @property
    def total(self):
        return 8 if self.base.calibrated else 17

    @property
    def quality(self):
        if not self.fit or not self.hits:
            return None
        error = mean(hit.error for hit in self.hits)
        jitter = mean(hit.jitter for hit in self.hits)
        cross = ((self.fit.cross_x or 0.) + (self.fit.cross_y or 0.)) * .5
        duration = mean(hit.seconds for hit in self.hits)
        manual = mean(hit.manual for hit in self.hits)
        return round(max(0., 100 - 1.35 * error - 3 * jitter - 16 * cross
                         - 5 * (self.fit.drift or 0.) - min(8, duration * .4) - manual * 5))

    @property
    def target(self):
        if self.stage in ("learn", "verify"):
            return self.index
        return None

    @property
    def instruction(self):
        if self.notice:
            return self.notice
        if self.paused:
            return "Kalibracija je pauzirana."
        title = DIRECTIONS[self.index][1] if self.index < len(DIRECTIONS) else ""
        if self.stage == "rest":
            return "Usmjeri daljinski prema centru i zadrži ga mirno."
        if self.stage == "learn":
            return f"SNIMAM – pomjeri prema {title}, jednim ravnomjernim zakretom, pa zadrži položaj."
        if self.stage == "return":
            return "Vrati daljinski prema centru i zadrži ga mirno za naredni korak."
        if self.stage == "verify":
            return f"SNIMAM – pomjeri kursor prema {title}. Zadrži ga 800 ms ili pritisni OK unutar cilja."
        return "Kalibracija je provjerena. Sačuvaj kao novi profil."

    def _sample(self, report):
        noise = self.noise
        self.samples.append(report)
        self.recent.append(report)
        while self.recent and report.at - self.recent[0].at > .50:
            self.recent.popleft()
        if self.anchor is None:
            self.anchor = report.channels
        if self.moved is None:
            active = any(abs(v - ref) >= max(12., 5.5 * n)
                         for v, ref, n in zip(report.channels, self.anchor, noise))
            self.above = self.above + 1 if active else 0
            if self.above >= 4:
                self.moved = report.at
        if len(self.recent) < 15 or report.at - self.recent[0].at < .45:
            return False
        columns = zip(*(sample.channels for sample in self.recent))
        for column, sigma in zip(columns, noise):
            values = sorted(column)
            trim = len(values) // 10
            if values[-1-trim] - values[trim] > max(9, 8 * sigma):
                return False
        return True

    def feed(self, report):
        if self.paused or self.stage in ("complete", "failed") or report.channels is None:
            return None
        if self.last_at is not None and report.at <= self.last_at:
            return None
        gap = self.last_at is not None and report.at - self.last_at > MAX_VERIFY_GAP
        self.last_at = report.at
        if self.started is None:
            self.started = report.at
        if self.stage == "verify":
            return self._verify(report, gap, self.pointer.update(report))
        if gap:
            self.recent.clear()
            self.above = 0
        if self.stage == "rest":
            if gap:
                self.samples.clear()
                self.started = report.at
            self.samples.append(report)
            if self.elapsed < 1.5 or len(self.samples) < 60:
                return None
            values = [sample.channels for sample in self.samples]
            try:
                self.bias, self.noise = measure_rest(values, range(3))
            except ValueError:
                self._step("rest")
                self.notice = "Primijećen je pokret. Zadrži daljinski mirno prema centru."
                return None
            self.phases["rest"] = self.samples
            self._step("learn")
            return "rest"
        quiet = self._sample(report)
        if self.elapsed > 22:
            self.interrupt("Korak nije završen. Nastavi ili ponovi korak.")
            return None
        if not quiet or self.moved is None or report.at - self.moved < .8:
            return None
        if self.stage == "return":
            self._step("verify" if self.fit else "learn")
            return None
        self.phases[DIRECTIONS[self.index][0]] = self.samples
        self.index += 1
        if self.index == len(DIRECTIONS):
            try:
                self.fit = fit_radar(self.base, self.phases)
                self.pointer = Pointer(self.fit.settings)
                self.index = 0
            except ValueError as exc:
                self._step("failed")
                self.notice = str(exc) + " Pokreni ponovno mjerenje."
                return None
        self._step("return")
        return "sample"

    def _verify(self, report, gap, delta):
        dx, dy = delta
        x, y = self.cursor
        x, y = x + dx, y + dy
        distance = hypot(x, y)
        if distance > 188:
            x, y = x * 188 / distance, y * 188 / distance
        self.cursor = (x, y)
        if not self.trail or self.trail[-1] != self.cursor:
            self.trail.append(self.cursor)
        down = report.data[17:19] == b"\x80\x44"
        confirm = down and not self.ok
        self.ok = down
        if gap:
            self.inside.clear()
        gx, gy = goal(self.index)
        if hypot(x - gx, y - gy) > HIT_RADIUS:
            self.inside.clear()
            return None
        self.inside.append((report.at, x, y))
        if not confirm and report.at - self.inside[0][0] < HOLD:
            return None
        cx = mean(point[1] for point in self.inside)
        cy = mean(point[2] for point in self.inside)
        error = mean(hypot(px - gx, py - gy) for _, px, py in self.inside)
        jitter = sqrt(mean((px - cx)**2 + (py - cy)**2 for _, px, py in self.inside))
        self.hits.append(Hit(error, jitter, self.elapsed, confirm))
        self.index += 1
        self._step("complete" if self.index == len(DIRECTIONS) else "return")
        return "hit"
