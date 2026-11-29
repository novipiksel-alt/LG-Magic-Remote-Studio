"""Protect the live desktop output while leaving the precision filter unchanged."""
from math import isfinite
from statistics import median

from .motion import MAX_GAP, Pointer

MAX_REPORT_AGE = .15
REST_WINDOW = .30
REST_TIMEOUT = .48


class SmartMotion:
    def __init__(self, settings):
        self.pointer = Pointer(settings)
        self.reset()

    def reset(self, *, check_rest=False):
        self.pointer.reset()
        self.last = None
        self.rest = [] if check_rest else None

    def pause(self, now):
        self.pointer.pause(now)
        if self.rest and now - self.rest[-1][0] > MAX_GAP:
            self.rest.clear()

    def update(self, report, now=None):
        at = report.at
        if not report.live_motion:
            if self.last is not None and report.channels is not None:
                self.reset(check_rest=self.rest is not None)
            return 0, 0
        if not isfinite(at) or (now is not None and now - at > MAX_REPORT_AGE):
            self.reset(check_rest=self.rest is not None)
            return 0, 0
        if self.last is not None and at <= self.last:
            return 0, 0
        if self.rest and at - self.last > MAX_GAP:
            self.rest.clear()
        self.last = at
        if self.rest is not None:
            self.rest.append((at, report.channels))
            duration = at - self.rest[0][0]
            if duration < REST_TIMEOUT and (len(self.rest) < 25 or duration < REST_WINDOW):
                return 0, 0
            if len(self.rest) >= 25:
                self.correct_bias()
            self.rest = None
        return self.pointer.update(report)

    def correct_bias(self):
        pointer = self.pointer
        settings = pointer.settings
        if not settings.calibrated:
            return
        columns = list(zip(*(channels for _, channels in self.rest)))
        if any(max(column) - min(column) > max(7, 8 * noise)
               for column, noise in zip(columns, settings.noise)):
            return
        for axis in pointer.axes:
            center, noise = settings.bias[axis], settings.noise[axis]
            if any(abs(value - center) > max(4, 3 * noise) for value in columns[axis]):
                return
        for index, axis in enumerate(pointer.axes):
            center = settings.bias[axis]
            pointer.bias[index] = center + max(-3., min(3., median(columns[axis]) - center))
