import importlib.util
import os
import subprocess
import sys

import pytest


def run_gui(script):
    if (importlib.util.find_spec("PySide6") is None
            or importlib.util.find_spec("PySide6.QtWidgets") is None):
        pytest.skip("PySide6 Essentials je potreban za desktop test.")
    result = subprocess.run(
        [sys.executable, "-c", script],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_desktop_demo():
    script = """
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from magic_remote.controls import Config
from magic_remote.gui import THEME, Window

app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(THEME)
window = Window(Config(), simulated=True)
window.show()

def check():
    try:
        assert "Demo" in window.status.text()
        assert window.chart.samples
        assert "fd " in window.raw.toPlainText()
        assert "0xFD" in window.descriptor.toPlainText()
        assert not window.output.isEnabled()
        window.remote_buttons["Mute"].click()
        assert window.selected == "Mute"
        window.tabs.setCurrentIndex(0)
        window.remote_buttons["OK / Wheel"].click()
        assert window.selected == "OK / Wheel"
        assert window.tabs.currentIndex() == 1
        assert window.action.currentData() == "left"
        window.action.setCurrentIndex(window.action.findData("right"))
        assert window.config.profile.actions["OK / Wheel"] == "right"
        window.action.setCurrentIndex(window.action.findData("left"))
        assert window.config.profile.actions["OK / Wheel"] == "left"
    except Exception:
        import traceback
        traceback.print_exc()
        app.exit(1)
    finally:
        window.close()

QTimer.singleShot(700, check)
raise SystemExit(app.exec())
"""
    run_gui(script)

def test_air_mouse_independent_activation_and_errors():
    run_gui("""
import os
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from magic_remote.controls import Config
from magic_remote.gui import Window, Worker
from magic_remote.hid import Report
from magic_remote.output import VirtualInput

app = QApplication([])
runtime = TemporaryDirectory()
os.environ["XDG_RUNTIME_DIR"] = runtime.name
config = Config()
path = Path(runtime.name) / "config.json"
config.profile.motion = replace(config.profile.motion, calibrated=True, bias=(1, 2, 3, 4, 5, 6))
config.save(path)
Worker.run = lambda self: None
window = Window(Config.load(path))
window.show()
devices = []

class Device:
    def __init__(self, _events, name):
        self.name = name
        self.events = []
        devices.append(self)
    def write(self, *event):
        self.events.append(event)
    def syn(self):
        pass
    def close(self):
        pass

def check():
    try:
        assert window.air.isEnabled()
        with patch("magic_remote.output.VirtualInput", side_effect=OSError("/dev/uinput: Permission denied")):
            window.air.click()
        assert not window.air.isChecked()
        assert "Permission denied" in window.air_status.text()
        assert "--uinput" in window.air_status.text()
        with patch("magic_remote.output.VirtualInput", side_effect=lambda **kw: VirtualInput(Device, **kw)):
            window.air.click()
            assert window.air.isChecked() and not window.output.isChecked()
            assert [device.name.split()[-1] for device in devices] == ["Pointer"]
            data = bytes.fromhex("fd ae 8a fd 19 01 00 ff 00 00 07 02 77 fd 31 ef 75 00 00 00")
            at = monotonic()
            for index in range(42):
                window.worker.received.emit("report", Report(at + index / 78, data))
            assert devices[0].events
            window.output.click()
            assert window.air.isChecked() and window.output.isChecked()
            assert [device.name.split()[-1] for device in devices] == ["Pointer", "Keyboard"]
            window.output.click()
            assert window.air.isChecked()
            window.air.click()
            assert window.engine.output is None
        window.config.profile.motion = replace(window.config.profile.motion, calibrated=False)
        window.load_motion()
        window.air.click()
        assert not window.air.isChecked() and "Kalibrišite" in window.air_status.text()
    except Exception:
        import traceback
        traceback.print_exc()
        app.exit(1)
    finally:
        window.close()

QTimer.singleShot(0, check)
raise SystemExit(app.exec())
""")


def test_guided_calibration_preserves_existing_profile_settings():
    run_gui("""
import os
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from magic_remote.capture import read_capture
from magic_remote.controls import Config
from magic_remote.gui import Window, Worker
from magic_remote.motion import MOTION_GUIDE

app = QApplication([])
temporary = TemporaryDirectory()
os.environ["XDG_CONFIG_HOME"] = temporary.name
Worker.run = lambda self: None
config = Config()
config.profile.actions["OK / Wheel"] = "left"
window = Window(config)
window.show()
phases = defaultdict(list)
for report, phase in read_capture(Path("tests/fixtures/mr15ra-guided.jsonl.gz")):
    phases[phase].append(report)

def check():
    try:
        for phase, _, _ in MOTION_GUIDE:
            assert window.guide_button.isEnabled()
            window.guide_button.click()
            assert window.calibrating and not window.air.isEnabled()
            window.collect_timer.stop()
            window.collect = phases[phase]
            window.finish_samples()
        assert window.air.isEnabled() and not window.calibrating
        saved = Config.load().profile
        assert saved.motion.guided and saved.motion.calibrated
        assert (saved.motion.horizontal, saved.motion.vertical) == (2, 0)
        assert saved.actions == {"OK / Wheel": "left"}
        assert "mrtva zona" in window.motion_diagnostics.text()
        window.recenter_button.click()
        assert "X11" in window.air_status.text()
    except Exception:
        import traceback
        traceback.print_exc()
        app.exit(1)
    finally:
        window.close()

QTimer.singleShot(0, check)
raise SystemExit(app.exec())
""")


def test_main_switch_red_and_gui_stay_synchronized_in_both_directions():
    run_gui("""
import os
from tempfile import TemporaryDirectory
from dataclasses import replace
from time import monotonic
from unittest.mock import patch
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from magic_remote.controls import Config
from magic_remote.gui import Window, Worker
from magic_remote.hid import Report
from magic_remote.output import VirtualInput

temp = TemporaryDirectory()
os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_RUNTIME_DIR"] = temp.name
Worker.run = lambda self: None
app = QApplication([])
config = Config()
config.profile.motion = replace(config.profile.motion, calibrated=True)
window = Window(config)
window.show()

class Device:
    def __init__(self, *args, **kwargs):
        pass
    def write(self, *args):
        pass
    def syn(self):
        pass
    def close(self):
        pass

def send(code):
    data = bytes.fromhex("fd 00 00 fd") + bytes(13) + code.to_bytes(2, "big") + bytes(1)
    window.worker.received.emit("report", Report(monotonic(), data))

def check():
    try:
        assert window.action.currentData() == "left"
        with patch("magic_remote.output.VirtualInput", side_effect=lambda **kw: VirtualInput(Device, **kw)):
            assert not window.main_power.isChecked()
            send(0)
            send(0x8072)
            assert window.main_power.isChecked() and window.air.isChecked() and window.output.isChecked()
            send(0x8072)
            assert window.main_power.isChecked()
            send(0)
            send(0x8072)
            assert not any(field.isChecked() for field in (window.main_power, window.air, window.output))
            window.main_power.click()
            assert window.air.isChecked() and window.output.isChecked()
            window.main_power.click()
            assert not window.air.isChecked() and not window.output.isChecked()
            window.activation.setCurrentIndex(window.activation.findData("Mute"))
            assert Config.load().profile.activation_button == "Mute"
            send(0)
            send(0x8072)
            assert not window.main_power.isChecked()
            send(0)
            send(0x8009)
            assert window.main_power.isChecked()
            window.action.setCurrentIndex(window.action.findData("right"))
            assert Config.load().profile.actions["OK / Wheel"] == "right"
        assert Config.load().profile.motion.calibrated
    except Exception:
        import traceback
        traceback.print_exc()
        app.exit(1)
    finally:
        window.close()

QTimer.singleShot(0, check)
raise SystemExit(app.exec())
""")


def test_radar_isolates_output_and_saves_a_new_profile_with_rollback():
    run_gui("""
import os
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QInputDialog
from magic_remote.controls import Config
from magic_remote.gui import Window, Worker
from magic_remote.hid import Report, parse_descriptor
from magic_remote.radar import Fit
from magic_remote.session import descriptor_fixture

temp = TemporaryDirectory()
os.environ["XDG_CONFIG_HOME"] = temp.name
Worker.run = lambda self: None
app = QApplication([])
config = Config()
config.profile.actions["←"] = "browser_back"
config.profile.motion.calibrated = True
old = deepcopy(config.profile)
config.save()
window = Window(config)
window.tabs.setCurrentWidget(window.radar)
window.show()
mac = "02:00:00:00:00:42"
data = bytes.fromhex("fd 00 00 fd") + bytes(13) + bytes.fromhex("80 44 00")

def check():
    try:
        window.worker.received.emit("descriptor", (descriptor_fixture(), parse_descriptor(descriptor_fixture())))
        window.worker.received.emit("status", ("HIDRAW", mac, None, True))
        assert not window.radar.start_button.isEnabled()
        for index in range(25):
            window.worker.received.emit("report", Report(index / 100, data))
        window.radar.refresh()
        assert window.radar.start_button.isEnabled()
        window.radar.start_button.click()
        assert window.radar_locked and window.engine.output is None
        assert not window.output.isEnabled() and not window.air.isEnabled()
        with patch.object(window.engine.motion, "update", side_effect=AssertionError("sistemski izlaz")):
            window.worker.received.emit("report", Report(.30, data))
        assert Config.load().profile == old
        window.radar.session.fit = Fit(deepcopy(old.motion), 0, 0, 0)
        window.radar.session.stage = "complete"
        with patch.object(QInputDialog, "getText", return_value=("Radar test", True)):
            window.radar.save()
        saved = Config.load()
        assert saved.active == "Radar test" and saved.target_mac == mac and saved.profiles["Default"] == old
        assert saved.profile.actions == old.actions
        assert window.radar.teach_button.isEnabled()
        window.radar.restore_button.click()
        assert Config.load().active == "Default" and Config.load().target_mac == mac
        assert Config.load().profile == old
        assert window.radar.canvas.grab().width() > 0
    except Exception:
        import traceback
        traceback.print_exc()
        app.exit(1)
    finally:
        window.close()

QTimer.singleShot(0, check)
raise SystemExit(app.exec())
""")


def test_radar_starts_and_moves_without_local_output_then_restores_prior_flags():
    run_gui("""
import os
from struct import pack
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from magic_remote.controls import Config
from magic_remote.gui import Window, Worker
from magic_remote.hid import Report
from magic_remote.output import VirtualInput
from magic_remote.radar import goal

temp = TemporaryDirectory()
os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_RUNTIME_DIR"] = temp.name
Worker.run = lambda self: None
app = QApplication([])
config = Config()
config.profile.motion.calibrated = True
window = Window(config)
window.radar.compatible = True
window.connected_mac = "02:00:00:00:00:42"
window.tabs.setCurrentWidget(window.radar)
window.show()
calls = []

class Device:
    def __init__(self, *args, **kwargs):
        calls.append("uinput")
    def write(self, *args):
        pass
    def syn(self):
        pass
    def close(self):
        pass

def send(index, dy=0, ok=False):
    data = bytes([0xfd, 0, index % 256, 0xfd, 0]) + pack(">6h", 0, dy, 0, 0, 0, 0)
    data += bytes.fromhex("80 44 00" if ok else "00 00 00")
    window.worker.received.emit("report", Report(index / 100, data))

def check():
    try:
        with patch("magic_remote.output.VirtualInput", side_effect=lambda **kw: VirtualInput(Device, **kw)):
            window.start_radar()
            model = window.radar.session
            assert model.stage == "verify" and model.cursor == (0, 0)
            assert window.radar.canvas.session.pointer is not None
            for index in range(30):
                send(index, -240)
            assert model.cursor[1] < -30 and not calls
            window.cancel_radar()
            assert not window.output.isChecked() and not window.air.isChecked()

            window.output.setChecked(True)
            window.air.setChecked(True)
            window.start_radar()
            assert window.engine.output is None
            window.cancel_radar()
            assert window.output.isChecked() and window.air.isChecked()

            window.start_radar()
            model = window.radar.session
            model.index = 7
            model.cursor = goal(7)
            send(100, ok=True)
            assert model.stage == "complete" and model.cursor == (0, 0)
            assert window.output.isChecked() and window.air.isChecked()

            window.cancel_radar()
            window.select_radar_remote("02:00:00:00:00:43")
            window.connected_mac = window.trial_mac
            window.radar.compatible = True
            window.start_radar()
            assert window.radar.session.stage == "rest" and window.radar.session.pointer is None
            window.cancel_radar()
            assert window.output.isChecked() and window.air.isChecked()
    except Exception:
        import traceback
        traceback.print_exc()
        app.exit(1)
    finally:
        window.close()

QTimer.singleShot(0, check)
raise SystemExit(app.exec())
""")


def test_language_switch_reuses_live_window_worker_and_fits_labels():
    run_gui("""
import os
import sys
from tempfile import TemporaryDirectory
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialogButtonBox
from magic_remote.controls import Config
from magic_remote.gui import Window, Worker

temp = TemporaryDirectory()
os.environ["XDG_CONFIG_HOME"] = temp.name
Worker.run = lambda self: None
app = QApplication([])
config = Config()
window = Window(config)
window.show()
worker = window.worker

def check():
    try:
        for code, target in (
            ("en", "Radar calibration"),
            ("de", "Radarkalibrierung"),
            ("fr", "Calibrage radar"),
            ("sr_Latn", "Radar kalibracija"),
        ):
            window.language.setCurrentIndex(window.language.findData(code))
            assert window.worker is worker and window.config is config
            assert window.tabs.tabText(window.tabs.indexOf(window.radar)) == target
            window.tabs.setCurrentWidget(window.radar)
            app.processEvents()
            for button in (window.radar.register_button, window.radar.restore_button):
                assert button.fontMetrics().horizontalAdvance(button.text()) + 8 < button.width()
            assert window.main_power.text() == {"en": "Main switch", "de": "Hauptschalter",
                                                "fr": "Commande principale", "sr_Latn": "Glavni prekidač"}[code]
            assert Config.load().language == code
        dialog = QDialogButtonBox(QDialogButtonBox.Cancel)
        assert dialog.button(QDialogButtonBox.Cancel).text() == "Odustani"
        assert "magic_remote.voice" not in sys.modules
        assert "magic_remote.voice_gui" not in sys.modules
    except Exception:
        import traceback
        traceback.print_exc()
        app.exit(1)
    finally:
        window.close()

QTimer.singleShot(0, check)
raise SystemExit(app.exec())
""")
