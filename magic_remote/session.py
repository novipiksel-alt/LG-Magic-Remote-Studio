"""HIDRAW lifecycle, dry-run fixtures and local input dispatch."""
import errno
import fcntl
import math
import os
import struct
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic

from .bluez import ConnectionPending, connect, paired_remotes
from .controls import ButtonTracker
from .mouse import DEFAULT_ACTIONS, HeldActions, NativeButtons, activation_choices
from .hid import Reader, Report, discover, parse_descriptor
from .smart_motion import SmartMotion


def descriptor_fixture():
    return bytes.fromhex((Path(__file__).parent / "fixtures/mr15ra_descriptor.hex").read_text())


def bluetooth_status(mac, reconnect):
    remotes = paired_remotes(mac)
    candidate = remotes[0] if len(remotes) == 1 else None
    if candidate and not candidate.connected and reconnect:
        connect(candidate)
    return (candidate.mac, candidate.battery) if candidate else (None, None)


def stream(mac=None, reconnect=True, stop=None, interval=0.2, connect_now=None):
    """Yield acquisition events even if a BlueZ call is waiting on D-Bus."""
    hid_retry, bluez_at, bluez_pending_until = 0., 0., 0.
    reader, opened, poll = None, None, None
    metadata = (None, None)
    bluez_error = hid_error = None
    last_status = None
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="BlueZ")
    try:
        while stop is None or not stop.is_set():
            now = monotonic()
            if poll is not None and poll.done():
                try:
                    metadata = poll.result()
                    bluez_error = None
                except ConnectionPending as exc:
                    bluez_error = str(exc)
                    bluez_pending_until = now + 12
                except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
                    metadata = (None, None)
                    bluez_error = f"BlueZ · {exc}"
                poll = None
            if opened and not opened.connected():
                reader.close()
                opened = reader = None
                hid_retry = now + 1
                hid_error = "HIDRAW prekinut · čekam daljinski"
            requested = connect_now is not None and connect_now.is_set()
            if poll is None and now >= bluez_pending_until and (now >= bluez_at or requested):
                bluez_at = now + 4
                if requested:
                    connect_now.clear()
                target = mac or (opened.mac if opened else None)
                poll = executor.submit(bluetooth_status, target, reconnect or requested)
            if reader is None and now >= hid_retry:
                available = discover(mac)
                if len(available) > 1:
                    hid_error = "Pronađeno je više daljinskih. Odaberite MAC adresu."
                elif available:
                    candidate = available[0]
                    try:
                        raw = candidate.descriptor()
                        try:
                            layouts = parse_descriptor(raw)
                        except ValueError as exc:
                            layouts = []
                            yield "notice", str(exc)
                        reader = Reader(candidate)
                        opened = candidate
                        hid_error = None
                        yield "descriptor", (raw, layouts)
                    except OSError as exc:
                        if exc.errno in (errno.EACCES, errno.EPERM):
                            hid_error = f"Pristup odbijen · {candidate.node}. Provjerite udev pravila."
                        elif exc.errno == errno.ENOENT:
                            hid_error = f"Nedostaje {candidate.node} · čekam HIDRAW"
                        else:
                            hid_error = f"HIDRAW · {exc}"
                        hid_retry = now + 2
                else:
                    hid_error = None
                    hid_retry = now + 0.5
            detail = (f"HIDRAW · {opened.node.name}" if opened else
                      hid_error or bluez_error or "Čekam HIDRAW · probudite daljinski")
            status = (detail, opened.mac if opened else metadata[0], metadata[1], opened is not None)
            if status != last_status:
                yield "status", status
                last_status = status
            if reader is not None:
                try:
                    report = reader.read(interval)
                except OSError as exc:
                    reader.close()
                    opened = reader = None
                    hid_retry = monotonic() + 1
                    hid_error = f"HIDRAW prekinut · {exc}"
                    last_status = (hid_error, status[1], status[2], False)
                    yield "status", last_status
                else:
                    if report is None:
                        yield "idle", monotonic()
                    elif report.report_id != 0xFE:
                        yield "report", report
            else:
                yield "idle", monotonic()
                if stop is not None:
                    stop.wait(interval)
                else:
                    from time import sleep
                    sleep(interval)
    finally:
        if reader is not None:
            reader.close()
        executor.shutdown(wait=False, cancel_futures=True)


def demo(stop):
    raw = descriptor_fixture()
    yield "descriptor", (raw, parse_descriptor(raw))
    yield "status", ("Demo · generisani izvještaji", None, None, True)
    start = monotonic()
    count = 0
    while not stop.wait(0.01):
        now = monotonic()
        elapsed = now - start
        values = [int(80 * math.sin(elapsed * (index + 1))) for index in range(6)]
        header = bytes([0xFD, count & 255, int(elapsed) % 4 == 2, 0xFD, 0x18])
        yield "report", Report(now, header + struct.pack(">6h", *values) + b"\x00" * 3)
        count += 1


class Engine:
    def __init__(self, config):
        self.lock = None
        self.output = None
        self.actions_enabled = False
        self.air_toggle_pending = False
        self.reconfigure(config)

    def disable_actions(self):
        if self.actions_enabled:
            try:
                self.held_actions.clear()
            finally:
                self.actions_enabled = False
                self.air_toggle_pending = False

    def reconfigure(self, config):
        actions_enabled = self.actions_enabled
        self.disable_actions()
        self.actions_enabled = actions_enabled
        self.actions = DEFAULT_ACTIONS | config.profile.actions
        self.activation_choices = activation_choices(config.button_signatures)
        legacy = next((button for button, action in config.profile.actions.items()
                       if action == "toggle_air" and button in self.activation_choices), None)
        fallback = "Red" if self.actions["Red"] == "toggle_air" and "Red" in self.activation_choices else legacy
        requested = config.profile.activation_button or legacy or "Power"
        self.activation_button = requested if requested in self.activation_choices else fallback
        self.control_down = False
        self.motion_live = False
        self.actions["Power"] = "none"
        signatures = config.button_signatures.copy()
        if "Power" not in self.activation_choices:
            signatures.pop("Power", None)
        self.buttons = ButtonTracker(signatures)
        self.native = NativeButtons(signatures)
        self.held_actions = HeldActions(self.actions, self.send_action)
        self.motion = SmartMotion(config.profile.motion)
        self.pointer = self.motion.pointer

    def enable(self, *, keyboard=True):
        from .output import VirtualInput
        if self.output is not None:
            if keyboard:
                self.output.enable_keyboard()
                self.actions_enabled = True
            return
        runtime = os.environ.get("XDG_RUNTIME_DIR")
        if not runtime:
            raise OSError("XDG_RUNTIME_DIR nedostaje.")
        lock = (Path(runtime) / "lg-magic-remote-studio.lock").open("a")
        try:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise OSError("Druga instanca već koristi lokalni izlaz.") from exc
            self.output = VirtualInput(keyboard=keyboard)
        except BaseException:
            lock.close()
            raise
        self.lock = lock
        self.actions_enabled = keyboard

    def send_action(self, button, action, down):
        if self.output is not None and action != "toggle_air":
            self.output.button(button, action, down)

    def take_air_toggle(self):
        pending = self.air_toggle_pending
        self.air_toggle_pending = False
        return pending

    def wheel(self, delta):
        name = "Wheel ↑" if delta > 0 else "Wheel ↓"
        action = self.actions[name]
        if action in ("scroll_up", "scroll_down"):
            direction = 1 if action == "scroll_up" else -1
            self.output.scroll(direction * abs(delta))
        else:
            for _ in range(abs(delta)):
                self.send_action(name, action, True)
                self.send_action(name, action, False)

    def dispatch_buttons(self, changes, at, blocked):
        for button, down in changes:
            if button == self.activation_button:
                if down != self.control_down:
                    self.control_down = down
                    self.motion.reset(check_rest=self.motion.rest is not None)
                    if down and not blocked:
                        self.held_actions.clear()
                        self.air_toggle_pending = True
            elif self.actions_enabled and not blocked:
                self.held_actions.update(button, down, at)

    def consume(self, kind, value, motion=False, *, blocked=False, now=None):
        changes = []
        if kind == "report" and value.data:
            if value.channels is not None:
                if self.motion_live and not value.live_motion and self.actions_enabled:
                    self.held_actions.clear()
                self.motion_live = value.live_motion
            changes.extend(self.buttons.expire(value.at, keep=self.activation_button))
            changes.extend(self.native.expire(value.at))
            learned = self.buttons.update(value)
            native, delta = self.native.update(value, learned_press=any(down for _, down in learned))
            changes.extend(learned)
            changes.extend(native)
            self.dispatch_buttons(changes, value.at, blocked)
            if self.actions_enabled and not blocked:
                if value.channels is not None:
                    self.held_actions.tick(value.at)
                if delta:
                    self.wheel(delta)
            if self.output is not None and motion and not blocked and not self.control_down:
                self.output.move(*self.motion.update(value, now))
        elif kind == "idle":
            self.motion.pause(value)
            changes.extend(self.buttons.expire(value))
            changes.extend(self.native.expire(value))
            self.dispatch_buttons(changes, value, blocked)
        elif kind == "status" and not value[3]:
            self.motion.reset()
            changes.extend(self.buttons.expire(float("inf")))
            changes.extend(self.native.expire(float("inf")))
            self.native.reset()
            self.buttons.armed.clear()
            self.buttons.last_pulse.clear()
            self.control_down = False
            self.motion_live = False
            if self.actions_enabled:
                self.held_actions.clear()
            self.air_toggle_pending = False
        return dict(changes)

    def close(self):
        self.motion.reset()
        if self.output is not None:
            try:
                try:
                    self.disable_actions()
                finally:
                    self.output.close()
            finally:
                self.lock.close()
                self.output = self.lock = None
