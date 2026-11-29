"""A local, explicitly enabled virtual pointer and keyboard."""
from evdev import UInput, UInputError, ecodes as e

from .controls import ACTIONS

KEYS = {
    "left": e.BTN_LEFT, "right": e.BTN_RIGHT, "middle": e.BTN_MIDDLE,
    "enter": e.KEY_ENTER, "escape": e.KEY_ESC, "space": e.KEY_SPACE,
    "up": e.KEY_UP, "down": e.KEY_DOWN, "arrow_left": e.KEY_LEFT,
    "arrow_right": e.KEY_RIGHT, "volume_up": e.KEY_VOLUMEUP,
    "volume_down": e.KEY_VOLUMEDOWN, "mute": e.KEY_MUTE, "play_pause": e.KEY_PLAYPAUSE,
    "next": e.KEY_NEXTSONG, "previous": e.KEY_PREVIOUSSONG, "browser_back": e.KEY_BACK,
}
CHORDS = {"zoom_in": e.KEY_KPPLUS, "zoom_out": e.KEY_KPMINUS}

KEYS.update({name: e.ecodes[name] for name in ACTIONS if name.startswith("KEY_")})


class VirtualInput:
    mouse_keys = (e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE)

    def __init__(self, factory=UInput, *, keyboard=True):
        self.factory = factory
        self.keyboard = None
        self.owners = {}
        self.mouse = self.create(
            "miš", "Pointer", {e.EV_KEY: self.mouse_keys, e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL]},
        )
        if keyboard:
            try:
                self.enable_keyboard()
            except BaseException:
                self.mouse.close()
                raise

    def create(self, kind, name, events):
        try:
            return self.factory(events, name=f"LG Magic Remote Studio {name}")
        except (OSError, UInputError) as exc:
            raise OSError(f"Virtualni {kind} · /dev/uinput · {exc}") from exc

    def enable_keyboard(self):
        if self.keyboard is None:
            keys = sorted((set(KEYS.values()) - set(self.mouse_keys)) | set(CHORDS.values()) | {e.KEY_LEFTCTRL})
            self.keyboard = self.create("tastatura", "Keyboard", {e.EV_KEY: keys})

    def move(self, x, y):
        for code, value in ((e.REL_X, x), (e.REL_Y, y)):
            if value:
                self.mouse.write(e.EV_REL, code, value)
        if x or y:
            self.mouse.syn()

    def scroll(self, delta):
        if delta:
            self.mouse.write(e.EV_REL, e.REL_WHEEL, delta)
            self.mouse.syn()

    def button(self, source, action, down):
        if action in ("scroll_up", "scroll_down") and down:
            self.scroll(1 if action == "scroll_up" else -1)
        if action in CHORDS and down and self.keyboard is not None:
            key = CHORDS[action]
            self.keyboard.write(e.EV_KEY, e.KEY_LEFTCTRL, 1)
            self.keyboard.write(e.EV_KEY, key, 1)
            self.keyboard.syn()
            self.keyboard.write(e.EV_KEY, key, 0)
            self.keyboard.write(e.EV_KEY, e.KEY_LEFTCTRL, 0)
            self.keyboard.syn()
        code = KEYS.get(action)
        if code is None:
            return
        device = self.mouse if action in ("left", "right", "middle") else self.keyboard
        if device is None:
            return
        owners = self.owners.setdefault(code, set())
        if down and not owners:
            device.write(e.EV_KEY, code, 1)
            device.syn()
        if down:
            owners.add(source)
        elif source in owners:
            owners.remove(source)
            if not owners:
                device.write(e.EV_KEY, code, 0)
                device.syn()

    def close(self):
        self.owners.clear()
        try:
            self.mouse.close()
        finally:
            if self.keyboard is not None:
                self.keyboard.close()
