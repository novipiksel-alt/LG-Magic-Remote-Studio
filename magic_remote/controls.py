"""Local configuration, learned button signatures and pointer processing."""
import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from .motion import MotionSettings, Pointer, measure_rest

BUTTONS = (
    "Power", "Input", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0",
    "List", "Q.View", "Vol +", "Vol −", "Mute", "CH +", "CH −", "Home", "Back",
    "↑", "←", "OK / Wheel", "→", "↓", "Exit", "Settings", "Info", "Voice",
    "Red", "Green", "Yellow", "Blue", "Wheel ↑", "Wheel ↓",
)
ACTIONS = {
    "none": "Bez akcije", "left": "Lijevi klik", "right": "Desni klik",
    "middle": "Srednji klik", "scroll_up": "Scroll gore", "scroll_down": "Scroll dolje",
    "enter": "Enter", "escape": "Escape", "space": "Razmak",
    "up": "Strelica gore", "down": "Strelica dolje", "arrow_left": "Strelica lijevo",
    "arrow_right": "Strelica desno", "volume_up": "Pojačaj", "volume_down": "Utišaj",
    "mute": "Mute", "play_pause": "Play / Pause", "next": "Sljedeći zapis",
    "previous": "Prethodni zapis", "zoom_in": "Ctrl + plus", "zoom_out": "Ctrl + minus",
    "toggle_air": "Uključi / isključi Air Mouse", "browser_back": "Prethodna stranica",
}
ACTIONS.update({f"KEY_{key}": f"Tastatura {key}" for key in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"})
ACTIONS.update({f"KEY_F{number}": f"F{number}" for number in range(1, 13)})


@dataclass(frozen=True)
class Signature:
    report_id: int
    mask: str
    released: str
    pressed: str
    pulse: bool = False

    def __post_init__(self):
        if type(self.report_id) is not int or not 0 <= self.report_id <= 255:
            raise ValueError("Nevažeći ID potpisa tipke.")
        mask, released, pressed = self.patterns
        if (type(self.pulse) is not bool or not 1 <= len(mask) <= 4095
                or len(mask) != len(released) or len(mask) != len(pressed)):
            raise ValueError("Nevažeća maska ili stanje potpisa tipke.")
        if self.pulse:
            if mask != b"\xff" * len(mask) or any(released):
                raise ValueError("Impuls treba imati potpuni HEX potpis.")
        elif released == pressed or any((off | on) & ~bits for bits, off, on in zip(mask, released, pressed)):
            raise ValueError("Nevažeća maska ili stanje potpisa tipke.")

    @property
    def patterns(self):
        return tuple(bytes.fromhex(value) for value in (self.mask, self.released, self.pressed))


def _constant(payloads):
    always, ever = bytearray(payloads[0]), bytearray(payloads[0])
    for sample in payloads[1:]:
        for index, value in enumerate(sample):
            always[index] &= value
            ever[index] |= value
    return always, ever


def learn(phases):
    """Use two press/release cycles, retaining bits that consistently flip."""
    groups = []
    for phase in phases:
        samples = {}
        for report in phase:
            key = (report.report_id, len(report.data))
            samples.setdefault(key, []).append(report.data[1:])
        groups.append(samples)
    if len(groups) != 4:
        raise ValueError("Potrebna su dva ciklusa pritiska i otpuštanja.")
    common = set.intersection(*(set(group) for group in groups))
    candidates = []
    for key in sorted(common):
        if key[1] < 2 or any(len(group[key]) < 3 for group in groups):
            continue
        off_always, off_ever = _constant(groups[0][key] + groups[2][key])
        on_always, on_ever = _constant(groups[1][key] + groups[3][key])
        stable = bytes(0xFF ^ ((off_min ^ off_max) | (on_min ^ on_max))
                       for off_min, off_max, on_min, on_max
                       in zip(off_always, off_ever, on_always, on_ever))
        mask = bytes(bits if (off ^ on) & bits else 0
                     for bits, off, on in zip(stable, off_always, on_always))
        if any(mask):
            off = bytes(bits & value for bits, value in zip(mask, off_always))
            on = bytes(bits & value for bits, value in zip(mask, on_always))
            candidates.append(Signature(key[0], mask.hex(), off.hex(), on.hex()))
    return candidates


def learn_pulse(phases):
    """Find identical, non-motion reports seen in both taps and absent at rest."""
    if len(phases) != 4:
        raise ValueError("Potrebna su dva odvojena impulsa.")
    unique = [{report.data for report in phase if len(report.data) >= 2 and report.report_id != 0xFD}
              for phase in phases]
    baseline = unique[0] | unique[2]
    candidates = (unique[1] & unique[3]) - baseline
    return [Signature(data[0], "ff" * (len(data) - 1), "00" * (len(data) - 1),
                      data[1:].hex(), pulse=True) for data in sorted(candidates)]


class ButtonTracker:
    def __init__(self, signatures):
        self.signatures = {}
        for button, signature in signatures.items():
            mask, released, pressed = signature.patterns
            key = signature.report_id, len(mask) + 1
            bits = [(index + 1, value, released[index], pressed[index])
                    for index, value in enumerate(mask) if value]
            self.signatures.setdefault(key, []).append((button, bits, signature.pulse))
        self.armed = set()
        self.held = {}
        self.last_pulse = {}

    def update(self, report):
        changes = []
        for button, bits, pulse in self.signatures.get((report.report_id, len(report.data)), ()):
            state = [report.data[index] & mask for index, mask, _, _ in bits]
            pressed = all(value == item[3] for value, item in zip(state, bits))
            if pulse:
                if pressed:
                    previous = self.last_pulse.get(button, float("-inf"))
                    self.last_pulse[button] = report.at
                    if report.at - previous > 0.18:
                        changes.extend(((button, True), (button, False)))
            elif pressed:
                if button in self.armed:
                    if button not in self.held:
                        changes.append((button, True))
                    self.held[button] = report.at
            elif all(value == item[2] for value, item in zip(state, bits)):
                self.armed.add(button)
                if self.held.pop(button, None) is not None:
                    changes.append((button, False))
            elif self.held.pop(button, None) is not None:
                self.armed.discard(button)
                changes.append((button, False))
        return changes

    def expire(self, now, seconds=0.5, *, keep=None):
        changes = []
        for button, seen in list(self.held.items()):
            if button != keep and now - seen > seconds:
                del self.held[button]
                self.armed.discard(button)
                changes.append((button, False))
        return changes


def calibrate(samples, horizontal, vertical, _deadzone):
    return measure_rest(samples, (horizontal, vertical))[0]


@dataclass
class Profile:
    motion: MotionSettings = field(default_factory=MotionSettings)
    actions: dict = field(default_factory=dict)
    device_mac: str | None = None
    signatures: dict | None = None
    activation_button: str | None = None


@dataclass
class Config:
    mac: str | None = None
    active: str = "Default"
    profiles: dict = field(default_factory=lambda: {"Default": Profile()})
    signatures: dict = field(default_factory=dict)
    reconnect: bool = True
    previous_profile: str | None = None
    language: str | None = None
    device_routes: dict = field(default_factory=dict)

    @property
    def path(self):
        home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        return home / "lg-magic-remote-studio" / "config.json"

    @property
    def profile(self):
        return self.profiles[self.active]

    @property
    def target_mac(self):
        return (getattr(self, "runtime_mac", None) or self.profile.device_mac
                or self.device_routes.get(self.active) or self.mac)

    @property
    def button_signatures(self):
        return self.signatures if self.profile.signatures is None else self.profile.signatures

    @classmethod
    def load(cls, path=None):
        from .hid import address
        settings = cls()
        path = path or settings.path
        try:
            payload = json.loads(path.read_text())
        except FileNotFoundError:
            return settings
        if payload["version"] != 1:
            raise ValueError("Nepodržana verzija konfiguracije.")
        settings.mac = address(payload["mac"]) if payload["mac"] is not None else None
        settings.active = payload["active"]
        settings.reconnect = payload["reconnect"]
        settings.language = payload.get("language") if isinstance(payload.get("language"), str) else None
        def signatures(items):
            if not set(items) <= set(BUTTONS):
                raise ValueError("Nevažeći potpisi tipki.")
            return {name: Signature(**item) for name, item in items.items()}

        settings.profiles = {
            name: Profile(MotionSettings(**item["motion"]), item["actions"],
                          address(item["device_mac"]) if item.get("device_mac") else None,
                          signatures(item["signatures"]) if item.get("signatures") is not None else None,
                          item.get("activation_button"))
            for name, item in payload["profiles"].items()
        }
        previous = payload.get("previous_profile")
        settings.previous_profile = previous if previous in settings.profiles else None
        settings.device_routes = {name: address(mac) for name, mac in payload.get("device_routes", {}).items()
                                  if name in settings.profiles}
        settings.signatures = signatures(payload["signatures"])
        if (settings.active not in settings.profiles or type(settings.reconnect) is not bool
                or not set(settings.signatures) <= set(BUTTONS)
                or any(not set(profile.actions) <= set(BUTTONS)
                       or any(action not in ACTIONS for action in profile.actions.values())
                       or (profile.activation_button is not None and profile.activation_button not in BUTTONS)
                       for profile in settings.profiles.values())):
            raise ValueError("Nevažeća konfiguracija profila.")
        return settings

    def save(self, path=None):
        from dataclasses import asdict
        path = path or self.path
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as handle:
            temp = Path(handle.name)
            try:
                json.dump({"version": 1, **asdict(self)}, handle, indent=2, ensure_ascii=False)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
                os.replace(temp, path)
            finally:
                temp.unlink(missing_ok=True)
