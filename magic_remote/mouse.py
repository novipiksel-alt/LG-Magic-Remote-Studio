"""Dekodiranje tipki MR15RA i vremenska obrada gestova miša."""

# Zajednički HID format ove porodice. Naučeni potpisi imaju prednost.
CODES = {
    0x8028: "Back", 0x8044: "OK / Wheel", 0x8006: "→", 0x8007: "←",
    0x8002: "Vol +", 0x8003: "Vol −", 0x8000: "CH +", 0x8001: "CH −",
    0x8009: "Mute", 0x8072: "Red",
}
DEFAULT_ACTIONS = {
    "OK / Wheel": "left", "←": "browser_back", "→": "right",
    "Wheel ↑": "scroll_up", "Wheel ↓": "scroll_down",
    "Vol +": "volume_up", "Vol −": "volume_down", "CH +": "zoom_in",
    "CH −": "zoom_out", "Mute": "mute", "Red": "toggle_air",
}
REPEATING = {"volume_up", "volume_down", "zoom_in", "zoom_out"}


def activation_choices(signatures):
    choices = (set(CODES.values()) - signatures.keys()
               | {name for name, signature in signatures.items() if not signature.pulse})
    power = signatures.get("Power")
    if power and power.report_id == 0xFD:
        mask, _, pressed = power.patterns
        if len(mask) != 19 or any(mask[:16]) or mask[18]:
            choices.discard("Power")
        else:
            # Only the button field can distinguish a stateful signature here.
            code_mask = int.from_bytes(mask[16:18], "big")
            code_match = int.from_bytes(pressed[16:18], "big")
            if any((code & code_mask) == code_match for code in (0, 0x803F, *CODES)):
                choices.discard("Power")
    return choices


class NativeButtons:
    def __init__(self, learned):
        self.learned = set(learned)
        self.reset()

    def reset(self):
        self.armed = False
        self.code = None
        self.held = None
        self.last = None
        self.last_wheel = None

    def expire(self, now):
        if self.last is not None and now - self.last > .35:
            held = self.held
            self.reset()
            return [(held, False)] if held else []
        return []

    def update(self, report, *, learned_press=False):
        if report.channels is None:
            return [], 0
        self.last = report.at
        code = int.from_bytes(report.data[17:19], "big")
        self.armed |= code == 0
        changes = []
        if code != self.code:
            if self.held:
                changes.append((self.held, False))
            name = CODES.get(code)
            self.held = name if self.armed and name and name not in self.learned and not learned_press else None
            if self.held:
                changes.append((self.held, True))
            self.code = code
        delta = int.from_bytes(report.data[19:20], "big", signed=True)
        wheel = (report.sequence_candidate, delta)
        duplicate = self.last_wheel == wheel
        self.last_wheel = wheel if delta else None
        name = "Wheel ↑" if delta > 0 else "Wheel ↓"
        return changes, delta if self.armed and not duplicate and name not in self.learned else 0


class HeldActions:
    def __init__(self, actions, send):
        self.actions = actions
        self.send = send
        self.held = {}

    def tick(self, at):
        for button, next_at in self.held.items():
            if at >= next_at:
                action = self.actions[button]
                self.send(button, action, False)
                self.send(button, action, True)
                self.held[button] = at + .12

    def update(self, button, down, at):
        action = self.actions.get(button, "none")
        if down:
            if button in self.held:
                return
            self.send(button, action, True)
            self.held[button] = at + .35 if action in REPEATING else float("inf")
        elif self.held.pop(button, None) is not None:
            self.send(button, action, False)

    def clear(self):
        for button in tuple(self.held):
            self.update(button, False, 0.)
