"""Qt desktop interface for telemetry, calibration and local mappings."""
from collections import Counter, deque
from dataclasses import replace
from threading import Event
from time import monotonic

from PySide6.QtCore import QLocale, QRectF, Qt, QSignalBlocker, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication, QComboBox as ProfileComboBox, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout,
    QMainWindow, QScrollArea, QSpinBox, QVBoxLayout, QWidget as QtWidget,
)

from . import i18n
from .qt_i18n import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QInputDialog, QLabel, QMessageBox,
    QPlainTextEdit, QPushButton, QTabWidget, QWidget, install_translators,
)

from .bluez import pair_new_remote, scan_remotes
from .capture import Capture
from .controls import ACTIONS, BUTTONS, Profile, learn, learn_pulse
from .hid import address
from .motion import MOTION_GUIDE, PRESET_NAMES, identify_axes, measure_rest
from .mouse import CODES, DEFAULT_ACTIONS
from .radar import compatible_descriptor
from .radar_gui import RadarPane
from .session import Engine, demo, stream

COLORS = ("#89e7c2", "#7daeff", "#f8bd76", "#f395cf", "#bba5ff", "#f17c83")
THEME = """
QWidget { background: #12151d; color: #e3e8f2; font-size: 13px; }
QLabel#title { font-size: 24px; font-weight: 700; }
QLabel#status { color: #89e7c2; }
QLabel#muted { color: #a3afc4; }
QFrame#panel { background: #1b2130; border: 1px solid #30394b; border-radius: 12px; }
QFrame#remote { background: #1b2130; border: 1px solid #3d4961; border-radius: 35px; }
QFrame#panel QLabel, QFrame#remote QLabel { background: transparent; }
QPushButton, QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {
  background: #252d3f; border: 1px solid #3a4760; border-radius: 6px; padding: 5px 9px;
}
QPushButton:hover, QPushButton:focus, QComboBox:focus { border-color: #89e7c2; }
QPushButton:checked { background: #25594e; border-color: #89e7c2; }
QPushButton[down="true"] { background: #8ce9c5; color: #12151d; }
QPushButton#mainPower { font-size: 17px; font-weight: 700; min-height: 37px; padding: 4px 24px; }
QPushButton:disabled { color: #8994a7; border-color: #30394b; }
QTabWidget::pane { border: 1px solid #30394b; }
QTabBar::tab { background: #1b2130; padding: 10px 22px; }
QTabBar::tab:selected { background: #2b354c; color: #a1f4d1; }
QScrollBar:vertical { background: #141923; border: 0; width: 10px; }
QScrollBar:horizontal { background: #141923; border: 0; height: 10px; }
QScrollBar::handle { background: #465570; border-radius: 4px; min-width: 16px; min-height: 16px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QCheckBox::indicator { width: 13px; height: 13px; border: 1px solid #61708a; border-radius: 3px; }
QCheckBox::indicator:checked { background: #89e7c2; border-color: #89e7c2; }
QPlainTextEdit { background: #10141d; border: 1px solid #30394b; padding: 7px;
                 font-family: monospace; }
"""


def label(value, name=""):
    widget = QLabel(value)
    widget.setObjectName(name)
    return widget


def panel(name="panel"):
    widget = QFrame()
    widget.setObjectName(name)
    return widget


class Worker(QThread):
    received = Signal(str, object)

    def __init__(self, mac, reconnect, simulated):
        super().__init__()
        self.stop = Event()
        self.connect_now = Event()
        self.mac, self.reconnect, self.simulated = mac, reconnect, simulated

    def run(self):
        source = (demo(self.stop) if self.simulated else
                  stream(self.mac, self.reconnect, self.stop, connect_now=self.connect_now))
        try:
            for kind, value in source:
                self.received.emit(kind, value)
        except Exception as exc:
            self.received.emit("status", (str(exc), self.mac, None, False))


class RegistrationWorker(QThread):
    result = Signal(object, str)

    def __init__(self, mac=None, parent=None):
        super().__init__(parent)
        self.mac = mac

    def run(self):
        try:
            if self.mac:
                pair_new_remote(self.mac)
                result = self.mac
            else:
                result = scan_remotes()
            self.result.emit(result, "")
        except Exception as exc:
            self.result.emit(None, str(exc))


class Chart(QWidget):
    def __init__(self):
        super().__init__()
        self.samples = deque(maxlen=450)
        self.setMinimumHeight(215)
        self.setAccessibleName("Grafikon šest preliminarnih senzorskih kanala")

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor("#10141d"))
        area = self.rect().adjusted(60, 13, -13, -19)
        if area.width() <= 0 or area.height() <= 0:
            return
        maximum = max(32, max((abs(value) for _, sample in self.samples for value in sample), default=0))
        for fraction in (0, 0.25, 0.5, 0.75, 1):
            y = area.top() + fraction * area.height()
            painter.setPen(QColor("#30394b"))
            painter.drawLine(area.left(), int(y), area.right(), int(y))
            if fraction in (0, 0.5, 1):
                painter.setPen(QColor("#a3afc4"))
                painter.drawText(QRectF(0, y - 8, 53, 16), Qt.AlignRight | Qt.AlignVCenter,
                                 str(int(maximum * (1 - 2 * fraction))))
        if len(self.samples) < 2:
            return
        end = self.samples[-1][0]
        for axis, color in enumerate(COLORS):
            painter.setPen(QPen(QColor(color), 1.5))
            path = QPainterPath()
            previous = None
            for at, values in self.samples:
                if at < end - 4:
                    continue
                x = area.right() - (end - at) * area.width() / 4
                y = area.center().y() - values[axis] * area.height() / (2 * maximum)
                if previous is None or at - previous > 0.2:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
                previous = at
            painter.drawPath(path)


class Window(QMainWindow):
    def __init__(self, config, simulated=False):
        super().__init__()
        self.setWindowTitle("LG Magic Remote Studio")
        self.resize(1130, 820)
        self.config, self.simulated = config, simulated
        self.engine = Engine(config)
        self.worker = None
        self.registration = None
        self.trial_mac = None
        self.trial_original = None
        self.radar_source = None
        self.radar_outputs = None
        self.connected_mac = None
        self.compatible_packets = 0
        self.button_plan = []
        self.record = None
        self.layouts = []
        self.counts = Counter()
        self.times = deque()
        self.raw_queue = deque(maxlen=240)
        self.started_at = None
        self.collect = None
        self.learning = None
        self.calibrating = False
        self.motion_phases = None
        self.selected = "OK / Wheel"
        self.remote_buttons = {}
        self.loading_motion = False

        view = QWidget()
        base = QVBoxLayout(view)
        base.setContentsMargins(18, 15, 18, 15)
        base.setSpacing(12)
        bar = QHBoxLayout()
        bar.addWidget(label("LG Magic Remote Studio", "title"))
        bar.addStretch()
        self.status = label("Pokretanje…", "status")
        self.battery = label("Baterija —", "muted")
        bar.addWidget(self.status)
        bar.addWidget(self.battery)
        bar.addSpacing(10)
        bar.addWidget(label("Jezik", "muted"))
        self.language = ProfileComboBox()
        for code, name in i18n.LANGUAGES.items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(self.language.findData(i18n.current))
        self.language.currentIndexChanged.connect(self.change_language)
        bar.addWidget(self.language)
        base.addLayout(bar)
        tools = QHBoxLayout()
        self.target = QPushButton("Daljinski")
        self.target.setEnabled(not simulated)
        self.target.clicked.connect(self.choose_remote)
        tools.addWidget(self.target)
        self.connect_button = connect_button = QPushButton("Poveži sada")
        connect_button.setEnabled(not simulated)
        connect_button.clicked.connect(lambda: self.worker.connect_now.set())
        tools.addWidget(connect_button)
        self.reconnect = QCheckBox("Automatsko povezivanje")
        self.reconnect.setChecked(config.reconnect)
        self.reconnect.setEnabled(not simulated)
        self.reconnect.toggled.connect(self.change_reconnect)
        tools.addWidget(self.reconnect)
        tools.addStretch()
        self.profile = ProfileComboBox()
        self.profile.addItems(config.profiles)
        self.profile.setCurrentText(config.active)
        self.profile.currentTextChanged.connect(self.change_profile)
        tools.addWidget(label("Profil", "muted"))
        tools.addWidget(self.profile)
        self.new_profile_button = add = QPushButton("Novi profil")
        add.clicked.connect(self.add_profile)
        tools.addWidget(add)
        self.output = QCheckBox("Lokalne akcije")
        self.output.setToolTip("Omogućava klikove, točkić, zvuk i zumiranje.")
        self.output.setEnabled(not simulated)
        self.output.toggled.connect(self.toggle_output)
        tools.addWidget(self.output)
        base.addLayout(tools)
        self.main_power = QPushButton("Glavni prekidač")
        self.main_power.setObjectName("mainPower")
        self.main_power.setCheckable(True)
        self.main_power.setAccessibleName("Glavni prekidač")
        self.main_power.setToolTip("Uključuje ili isključuje Air Mouse i lokalne akcije.")
        self.main_power.clicked.connect(self.toggle_main_power)
        base.addWidget(self.main_power, 0, Qt.AlignHCenter)
        body = QHBoxLayout()
        body.setSpacing(12)
        remote_scroll = QScrollArea()
        remote_scroll.setWidgetResizable(True)
        remote_scroll.setFixedWidth(292)
        remote_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        remote_scroll.setFrameShape(QFrame.NoFrame)
        remote_scroll.setWidget(self.build_remote())
        body.addWidget(remote_scroll)
        tabs = QTabWidget()
        tabs.addTab(self.build_telemetry(), "Telemetrija")
        tabs.addTab(self.build_mapping(), "Tipke")
        tabs.addTab(self.build_motion(), "Air Mouse")
        tabs.addTab(self.build_descriptor(), "HID deskriptor")
        self.radar = RadarPane(simulated)
        self.radar.started.connect(self.start_radar)
        self.radar.cancelled.connect(self.cancel_radar)
        self.radar.saved.connect(self.save_radar)
        self.radar.completed.connect(self.finish_radar)
        self.radar.register_requested.connect(self.register_remote)
        self.radar.restore_requested.connect(self.restore_previous)
        self.radar.teach_requested.connect(self.start_button_plan)
        self.radar.can_restore = bool(config.previous_profile and config.previous_profile != config.active)
        tabs.addTab(self.radar, "Radar kalibracija")
        body.addWidget(tabs, 1)
        self.tabs = tabs
        base.addLayout(body, 1)
        self.message = label("", "muted")
        self.message.setWordWrap(True)
        base.addWidget(self.message)
        self.setCentralWidget(view)
        self.refresh_mapping()
        self.load_motion()
        self.paint_timer = QTimer(self, interval=100)
        self.paint_timer.timeout.connect(self.refresh)
        self.paint_timer.start()
        self.collect_timer = QTimer(self, singleShot=True)
        self.collect_timer.timeout.connect(self.finish_samples)
        self.update_radar_controls()
        self.start_worker()

    def change_language(self):
        code = self.language.currentData()
        if code not in i18n.LANGUAGES:
            return
        install_translators(QApplication.instance(), code)
        self.config.language = code
        for widget in self.findChildren(QtWidget):
            refresh = getattr(widget, "refresh_text", None)
            if refresh:
                refresh()
        self.refresh_activation()
        self.refresh()
        self.radar.refresh()
        self.persist()

    def build_remote(self):
        remote = panel("remote")
        grid = QGridLayout(remote)
        grid.setContentsMargins(12, 19, 12, 19)
        rows = (
            ("Power", None, "Input"), ("1", "2", "3"), ("4", "5", "6"), ("7", "8", "9"),
            ("List", "0", "Q.View"), ("Vol +", "Mute", "CH +"), ("Vol −", "Home", "CH −"),
            ("Back", "↑", "Exit"), ("←", "OK / Wheel", "→"), ("Wheel ↑", "↓", "Wheel ↓"),
            ("Settings", "Info", "Voice"), ("Red", "Green", "Yellow"), (None, "Blue", None),
        )
        for row, names in enumerate(rows):
            for col, name in enumerate(names):
                if name is None:
                    continue
                button = QPushButton(name)
                button.setCheckable(True)
                button.setMinimumHeight(32)
                button.clicked.connect(lambda _, key=name: self.select_button(key))
                grid.addWidget(button, row, col)
                self.remote_buttons[name] = button
        return remote

    def build_telemetry(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        stats = QHBoxLayout()
        self.rate = label("0 paketa/s", "status")
        self.packet = label("Čekam izvještaje", "muted")
        stats.addWidget(self.rate)
        stats.addWidget(self.packet)
        stats.addStretch()
        self.capture_tag = QComboBox()
        self.capture_tag.addItems(["Bez oznake", "Mirovanje", "Zamah lijevo", "Zamah desno",
                                   "Zamah gore", "Zamah dolje", "Rotacija oko uzdužne ose", *BUTTONS])
        stats.addWidget(self.capture_tag)
        self.capture_button = QPushButton("Snimi JSONL")
        self.capture_button.clicked.connect(self.toggle_record)
        stats.addWidget(self.capture_button)
        layout.addLayout(stats)
        self.chart = Chart()
        layout.addWidget(self.chart, 2)
        legend = QHBoxLayout()
        self.channels = []
        for index, color in enumerate(COLORS):
            field = label(f"C{index + 1} —")
            field.setStyleSheet(f"color: {color}")
            legend.addWidget(field)
            self.channels.append(field)
        layout.addLayout(legend)
        layout.addWidget(label("RAW HEX  ·  posljednjih 240 izvještaja", "muted"))
        self.raw = QPlainTextEdit()
        self.raw.setReadOnly(True)
        self.raw.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.raw.document().setMaximumBlockCount(240)
        layout.addWidget(self.raw, 2)
        return widget

    def build_mapping(self):
        widget = QWidget()
        layout = QFormLayout(widget)
        self.button_name = label("")
        self.signature = label("Tipka čeka učenje.", "muted")
        self.signature.setWordWrap(True)
        self.action = QComboBox()
        for key, title in ACTIONS.items():
            self.action.addItem(title, key)
        self.action.currentIndexChanged.connect(self.change_action)
        self.activation = ProfileComboBox()
        self.activation.currentIndexChanged.connect(self.change_activation)
        self.learning_mode = QComboBox()
        self.learning_mode.addItems(["Stalno stanje", "Kratki impuls"])
        self.learn_button = QPushButton("Uči tipku")
        self.learn_button.clicked.connect(self.advance_learning)
        self.cancel_learn = QPushButton("Odustani")
        self.cancel_learn.setEnabled(False)
        self.cancel_learn.clicked.connect(self.abort_learning)
        self.clear_signature = QPushButton("Zaboravi potpis")
        self.clear_signature.clicked.connect(self.forget_button)
        self.learning_help = label("Odaberite tipku i započnite snimanje dok je otpuštena.", "muted")
        self.learning_help.setWordWrap(True)
        layout.addRow("Tipka", self.button_name)
        layout.addRow("Akcija u profilu", self.action)
        layout.addRow("Aktivaciona tipka", self.activation)
        layout.addRow("HID potpis", self.signature)
        layout.addRow("Način učenja", self.learning_mode)
        layout.addRow(self.learning_help)
        row = QHBoxLayout()
        for item in (self.learn_button, self.cancel_learn, self.clear_signature):
            row.addWidget(item)
        layout.addRow(row)
        return widget

    def build_motion(self):
        widget = QWidget()
        layout = QFormLayout(widget)
        instructions = label("Vođena kalibracija određuje dva kanala, njihov smjer i šum u mirovanju.", "muted")
        instructions.setWordWrap(True)
        layout.addRow(instructions)
        self.motion_preset = QComboBox()
        for key, name in PRESET_NAMES.items():
            self.motion_preset.addItem(name, key)
        self.motion_preset.currentIndexChanged.connect(self.motion_changed)
        layout.addRow("Režim", self.motion_preset)
        self.horizontal, self.vertical = QComboBox(), QComboBox()
        for field in (self.horizontal, self.vertical):
            field.addItems([f"C{index}" for index in range(1, 7)])
            field.currentIndexChanged.connect(self.motion_changed)
        self.invert_x, self.invert_y = QCheckBox(), QCheckBox()
        self.invert_x.toggled.connect(self.motion_changed)
        self.invert_y.toggled.connect(self.motion_changed)
        self.sensitivity = QDoubleSpinBox(minimum=0.01, maximum=25, singleStep=0.1)
        self.deadzone = QSpinBox(minimum=0, maximum=32768)
        self.smoothing = QDoubleSpinBox(minimum=0, maximum=1, singleStep=0.05)
        for field in (self.sensitivity, self.deadzone, self.smoothing):
            field.valueChanged.connect(self.motion_changed)
        self.calibration = label("", "muted")
        self.calibration.setWordWrap(True)
        self.calibrate_button = QPushButton("Kalibriši nulu")
        self.calibrate_button.clicked.connect(self.start_calibration)
        self.guide_button = QPushButton("Vođena kalibracija")
        self.guide_button.clicked.connect(self.guide_motion)
        self.cancel_calibration = QPushButton("Odustani")
        self.cancel_calibration.setEnabled(False)
        self.cancel_calibration.clicked.connect(self.abort_calibration)
        controls = QHBoxLayout()
        for button in (self.guide_button, self.calibrate_button, self.cancel_calibration):
            controls.addWidget(button)
        self.motion_diagnostics = label("", "muted")
        self.motion_diagnostics.setWordWrap(True)
        self.recenter_button = QPushButton("Centriraj kursor")
        self.recenter_button.setEnabled(not self.simulated)
        self.recenter_button.clicked.connect(self.recenter_cursor)
        self.air = QCheckBox("Air Mouse")
        self.air.setEnabled(not self.simulated)
        self.air.toggled.connect(self.toggle_air)
        self.air_status = label("", "muted")
        self.air_status.setWordWrap(True)
        layout.addRow("Horizontalni kanal", self.horizontal)
        layout.addRow("Vertikalni kanal", self.vertical)
        layout.addRow("Obrni horizontalni smjer", self.invert_x)
        layout.addRow("Obrni vertikalni smjer", self.invert_y)
        layout.addRow("Osjetljivost", self.sensitivity)
        layout.addRow("Najmanja mrtva zona", self.deadzone)
        layout.addRow("Izglađivanje", self.smoothing)
        layout.addRow(controls)
        layout.addRow(self.calibration)
        layout.addRow(self.air, self.air_status)
        layout.addRow(self.recenter_button)
        layout.addRow(self.motion_diagnostics)
        return widget

    def build_descriptor(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        self.descriptor = QPlainTextEdit("Čekam HID Report Descriptor")
        self.descriptor.setReadOnly(True)
        self.report_counts = QPlainTextEdit()
        self.report_counts.setReadOnly(True)
        layout.addWidget(self.descriptor, 2)
        layout.addWidget(label("Stvarne dužine ulaznih izvještaja", "muted"))
        layout.addWidget(self.report_counts, 1)
        return widget

    def start_worker(self):
        if self.worker is not None:
            self.worker.stop.set()
            self.worker.wait()
            self.worker.deleteLater()
            self.engine.consume("status", ("", None, None, False))
            self.clear_highlights()
        self.connected_mac = None
        self.layouts = []
        self.compatible_packets = 0
        self.refresh_radar_device()
        trial = self.trial_mac if self.radar_blocks_output else None
        self.worker = Worker(trial or self.config.target_mac, self.config.reconnect, self.simulated)
        self.worker.received.connect(self.receive)
        self.worker.start()
        if trial:
            self.worker.connect_now.set()

    def choose_remote(self):
        if self.radar_locked or self.config.profile.device_mac:
            return
        text, accepted = QInputDialog.getText(self, "Bluetooth daljinski",
                                              "MAC adresa · prazno za auto detekciju",
                                              text=self.config.target_mac or "")
        if not accepted:
            return
        try:
            self.config.mac = address(text.strip()) if text.strip() else None
        except ValueError as exc:
            self.message.setText(str(exc))
            return
        self.config.runtime_mac = None
        self.config.device_routes.pop(self.config.active, None)
        self.stop_local_output()
        self.persist()
        self.start_worker()

    def change_reconnect(self, enabled):
        self.config.reconnect = enabled
        self.persist()
        self.start_worker()

    @property
    def radar_locked(self):
        return self.radar.session is not None or self.trial_mac is not None

    @property
    def radar_blocks_output(self):
        session = self.radar.session
        return session.stage != "complete" if session else self.trial_mac is not None

    def radar_base_profile(self):
        mac = self.radar_source
        if not self.trial_mac or mac in (self.trial_original, self.config.target_mac):
            return self.config.profile
        return next((profile for profile in self.config.profiles.values() if profile.device_mac == mac), Profile())

    def suspend_radar_output(self):
        if self.radar_outputs is None:
            self.radar_outputs = self.output.isChecked(), self.air.isChecked()
        self.stop_local_output()

    def restore_radar_output(self):
        self.update_radar_controls()
        if self.radar_outputs is not None and not self.radar_blocks_output:
            actions, air = self.radar_outputs
            self.radar_outputs = None
            self.output.setChecked(actions)
            self.air.setChecked(air)

    def finish_radar(self):
        if self.trial_mac and self.worker.mac != self.config.target_mac:
            self.start_worker()
        self.restore_radar_output()

    def refresh_radar_device(self):
        compatible = compatible_descriptor(self.layouts)
        connected = self.connected_mac
        self.radar.compatible = self.simulated or bool(compatible and connected and self.compatible_packets >= 25)
        if self.radar_source and self.radar_source != connected:
            self.radar.compatible = False
        if self.simulated:
            self.radar.device_hint = "Demo · sačuvanje profila je isključeno."
        elif self.radar.busy:
            return
        elif self.radar.session and self.radar.session.stage == "complete":
            self.radar.device_hint = f"{self.radar_source} · verifikacija završena"
        elif connected and not compatible:
            self.radar.device_hint = f"{connected} · HID deskriptor nije podržan."
        elif self.radar.compatible:
            self.radar.device_hint = f"{connected} · potvrđen kompatibilan HID tok"
        else:
            device = self.trial_mac or connected
            self.radar.device_hint = (f"{device} · čekam kompatibilne pakete" if device else
                                     "Čekam kompatibilan daljinski. Probudite ga ili registrujte novi.")

    def update_radar_controls(self):
        locked = self.radar_locked
        self.radar.pending_device = self.trial_mac is not None
        self.output.setEnabled(not self.radar_blocks_output and not self.simulated
                               and not self.calibrating and self.learning is None)
        self.air.setEnabled(self.output.isEnabled())
        self.main_power.setEnabled(self.output.isEnabled())
        self.profile.setEnabled(not locked and not self.calibrating)
        self.new_profile_button.setEnabled(self.profile.isEnabled())
        self.target.setEnabled(not locked and not self.simulated and not self.config.profile.device_mac)
        self.reconnect.setEnabled(not locked and not self.simulated)
        self.action.setEnabled(not locked and self.selected != "Power")
        self.activation.setEnabled(not locked and not self.calibrating and self.learning is None)
        self.clear_signature.setEnabled(not locked and self.learning is None)
        self.learn_button.setEnabled(not locked)
        self.recenter_button.setEnabled(not locked and not self.simulated and not self.calibrating)
        self.radar.can_restore = bool(self.config.previous_profile and self.config.previous_profile != self.config.active)
        self.radar.refresh()

    def start_radar(self):
        if not self.radar.compatible or self.radar.session or self.calibrating or self.learning is not None:
            return
        self.suspend_radar_output()
        self.radar_source = self.connected_mac
        self.radar.begin(self.radar_base_profile().motion)
        self.update_radar_controls()

    def cancel_radar(self):
        if self.registration and not self.registration.isInterruptionRequested():
            self.registration.requestInterruption()
            self.radar.device_hint = ("Uparivanje je pokrenuto; odustajem od izrade profila."
                                      if self.registration.mac else "Zaustavljam Bluetooth pretragu…")
            return
        self.radar.clear()
        self.radar_source = None
        if self.trial_mac:
            self.trial_mac = self.trial_original = None
            if self.worker.mac != self.config.target_mac:
                self.start_worker()
        self.restore_radar_output()

    def register_remote(self):
        if self.registration or self.radar_locked or self.calibrating or self.learning is not None:
            return
        self.radar.ready_to_teach = False
        self.run_registration()

    def run_registration(self, mac=None):
        worker = self.registration = RegistrationWorker(mac, self)
        self.radar.busy = True
        self.radar.device_hint = "Uparujem odabrani uređaj…" if mac else "Tražim daljinske · probudi novi uređaj."
        worker.result.connect(self.registration_finished)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def registration_finished(self, result, error):
        worker = self.sender()
        if worker is not self.registration:
            return
        self.registration = None
        self.radar.busy = False
        if worker.isInterruptionRequested():
            self.refresh_radar_device()
            return
        if error:
            self.radar.device_hint = f"Registracija · {error}"
            return
        if worker.mac:
            self.select_radar_remote(result)
            return
        if not result:
            self.radar.device_hint = "Nije pronađen podržani model daljinskog."
            return
        labels = [f"{device.mac} · {'uparen' if device.paired else 'novi'}" for device in result]
        labels = list(dict.fromkeys(labels))
        selected, accepted = QInputDialog.getItem(self, "Registruj novi daljinski",
                                                   "Pronađeni kandidati za MR15RA", labels, 0, False)
        if not accepted:
            self.refresh_radar_device()
            return
        mac = selected.split()[0]
        if any(item.mac == mac and item.paired for item in result):
            self.select_radar_remote(mac)
        elif QMessageBox.question(self, "Bluetooth uparivanje",
                                  f"Upari novi daljinski {mac}?") == QMessageBox.Yes:
            self.run_registration(mac)
        else:
            self.refresh_radar_device()

    def select_radar_remote(self, mac):
        self.suspend_radar_output()
        self.trial_original = self.connected_mac
        self.trial_mac = mac
        self.start_worker()
        self.update_radar_controls()

    def save_radar(self, settings):
        if not self.radar.session or self.radar.session.stage != "complete":
            return
        if not self.radar_source:
            self.message.setText("Kalibracija nema potvrđen uređaj.")
            return
        current, previous = self.config.active, self.config.previous_profile
        routes = self.config.device_routes.copy()
        mac = self.radar_source
        default = f"Radar · {mac[-5:]}"
        name, accepted = QInputDialog.getText(self, "Sačuvaj kalibraciju", "Naziv novog profila", text=default)
        if not accepted:
            return
        name = name.strip()
        if not name or name in self.config.profiles:
            self.message.setText("Unesi novi, jedinstveni naziv profila.")
            return
        base = self.radar_base_profile()
        signatures = self.config.button_signatures if base is self.config.profile else (base.signatures or {})
        self.config.profiles[name] = Profile(settings, base.actions.copy(), mac, signatures.copy(),
                                             base.activation_button)
        original_mac = self.trial_original if self.trial_mac else mac
        if original_mac and not (self.config.profile.device_mac or routes.get(current) or self.config.mac):
            self.config.device_routes[current] = original_mac
        self.config.active = name
        self.config.previous_profile = current
        if not self.persist():
            del self.config.profiles[name]
            self.config.active = current
            self.config.previous_profile = previous
            self.config.device_routes = routes
            return
        self.config.runtime_mac = None
        self.radar.clear(saved=True)
        self.radar_source = self.trial_mac = self.trial_original = None
        self.profile.blockSignals(True)
        self.profile.addItem(name)
        self.profile.setCurrentText(name)
        self.profile.blockSignals(False)
        self.reconfigure()
        self.refresh_mapping()
        self.load_motion()
        if self.worker.mac != self.config.target_mac:
            self.start_worker()
        self.restore_radar_output()

    def restore_previous(self):
        previous = self.config.previous_profile
        if self.radar_locked or not previous or previous == self.config.active:
            return
        self.config.previous_profile = self.config.active
        self.profile.setCurrentText(previous)
        self.update_radar_controls()

    def start_button_plan(self):
        self.button_plan = [name for name in DEFAULT_ACTIONS if not name.startswith("Wheel ")]
        self.next_button_plan()

    def next_button_plan(self):
        if not self.button_plan:
            return
        self.select_button(self.button_plan.pop(0))
        self.learning_help.setText("Vođeno programiranje · otpusti označenu tipku, pa pokreni „Uči tipku“.")

    def persist(self):
        if self.simulated:
            return False
        try:
            self.config.save()
        except OSError as exc:
            self.message.setText(f"Spremanje konfiguracije nije uspjelo · {exc}")
            return False
        return True

    def clear_highlights(self):
        for widget in self.remote_buttons.values():
            if widget.property("down"):
                self.highlight(widget, False)

    @staticmethod
    def highlight(widget, down):
        widget.setProperty("down", down)
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def reconfigure(self):
        try:
            self.engine.reconfigure(self.config)
        except OSError as exc:
            self.stop_local_output()
            self.message.setText(f"Lokalni izlaz · {exc}")
            self.engine.reconfigure(self.config)
        self.clear_highlights()
        self.refresh_activation()

    def change_profile(self, name):
        if name in self.config.profiles and not self.radar_locked:
            self.config.runtime_mac = None
            self.config.active = name
            if self.worker.mac != self.config.target_mac:
                self.stop_local_output()
                self.start_worker()
            self.reconfigure()
            self.refresh_mapping()
            self.load_motion()
            self.persist()
            self.radar.ready_to_teach = False
            self.update_radar_controls()

    def add_profile(self):
        if self.calibrating or self.radar_locked:
            return
        text, accepted = QInputDialog.getText(self, "Novi profil", "Naziv")
        name = text.strip()
        if accepted and name and name not in self.config.profiles:
            self.config.profiles[name] = Profile()
            self.profile.addItem(name)
            self.profile.setCurrentText(name)

    @staticmethod
    def uncheck(control):
        control.blockSignals(True)
        control.setChecked(False)
        control.blockSignals(False)

    def stop_local_output(self):
        self.uncheck(self.output)
        self.uncheck(self.air)
        self.engine.close()
        self.update_air_status()

    def output_error(self, exc):
        detail = str(exc)
        if "/dev/uinput" in detail:
            detail += " · Provjerite dozvole u aktivnoj lokalnoj sesiji (sudo ./install.sh --uinput)."
        return detail

    def toggle_output(self, enabled):
        if enabled and self.radar_blocks_output:
            self.uncheck(self.output)
            return
        try:
            if enabled:
                self.engine.enable()
            else:
                self.engine.disable_actions()
                if not self.air.isChecked():
                    self.engine.close()
        except (OSError, ImportError) as exc:
            self.uncheck(self.output)
            self.message.setText(f"Lokalne akcije · {self.output_error(exc)}")
        self.update_main_power()

    def toggle_main_power(self, enabled):
        if not enabled:
            self.stop_local_output()
            return
        if not self.main_power.isEnabled():
            self.update_main_power()
            return
        if not self.config.profile.motion.calibrated:
            self.update_main_power()
            self.message.setText("Kalibrišite nultu tačku prije uključivanja.")
            return
        try:
            self.engine.enable()
        except (OSError, ImportError) as exc:
            self.update_main_power()
            self.message.setText(f"Lokalne akcije · {self.output_error(exc)}")
            return
        with QSignalBlocker(self.output), QSignalBlocker(self.air):
            self.output.setChecked(True)
            self.air.setChecked(True)
        self.engine.motion.reset(check_rest=True)
        self.update_air_status()

    def update_main_power(self):
        self.main_power.setChecked(self.air.isChecked() or self.output.isChecked())

    def toggle_air(self, enabled):
        if enabled and self.radar_blocks_output:
            self.uncheck(self.air)
            return
        self.engine.motion.reset(check_rest=enabled)
        if enabled:
            if not self.config.profile.motion.calibrated:
                self.uncheck(self.air)
                self.air_status.setText("Kalibrišite nultu tačku prije uključivanja.")
                return
            try:
                self.engine.enable(keyboard=False)
            except (OSError, ImportError) as exc:
                self.uncheck(self.air)
                self.air_status.setText(self.output_error(exc))
                return
        elif not self.output.isChecked():
            self.engine.close()
        self.update_air_status()

    def update_air_status(self):
        if not self.config.profile.motion.calibrated and self.air.isChecked():
            self.air.setChecked(False)
        if self.simulated:
            status = "Demo · virtualni izlaz isključen"
        elif self.air.isChecked():
            status = "Virtualni miš aktivan"
        elif self.config.profile.motion.calibrated:
            status = "Spreman za uključivanje"
        else:
            status = "Potrebna kalibracija"
        self.air_status.setText(status)
        self.update_main_power()

    def select_button(self, name):
        if self.learning is not None:
            self.refresh_mapping()
            return
        self.selected = name
        self.tabs.setCurrentIndex(1)
        self.refresh_mapping()

    def refresh_mapping(self):
        for button, widget in self.remote_buttons.items():
            widget.setChecked(button == self.selected)
        self.button_name.setText(self.selected)
        self.action.blockSignals(True)
        self.action.setCurrentIndex(self.action.findData(self.engine.actions.get(self.selected, "none")))
        self.action.blockSignals(False)
        self.action.setEnabled(not self.radar_locked and self.selected != "Power")
        self.refresh_activation()
        sig = self.config.button_signatures.get(self.selected)
        code = next((value for value, name in CODES.items() if name == self.selected), None)
        if self.selected == "Power" and "Power" not in self.engine.activation_choices:
            text = "Nema potvrđenog Bluetooth koda za Power."
        elif sig:
            text = f"0x{sig.report_id:02X} · {sig.pressed if sig.pulse else sig.mask}"
        elif code is not None:
            text = f"Ugrađeni HID kod 0x{code:04X}"
        elif self.selected in ("Wheel ↑", "Wheel ↓"):
            text = "Ugrađeni HID pomak točkića"
        else:
            text = "Tipka čeka učenje."
        self.signature.setText(text)

    def refresh_activation(self):
        requested = self.config.profile.activation_button
        effective = self.engine.activation_button
        with QSignalBlocker(self.activation):
            self.activation.clear()
            active_name = i18n.tr(effective) if effective else i18n.tr("Bez tipke")
            self.activation.addItem(i18n.tr("Automatski · {0}").format(active_name), None)
            for name in BUTTONS:
                if name in self.engine.activation_choices:
                    self.activation.addItem(i18n.tr(name), name)
            if requested and requested not in self.engine.activation_choices:
                self.activation.addItem(i18n.tr("{0} nije dostupna · {1}").format(
                    i18n.tr(requested), active_name), requested)
            self.activation.setCurrentIndex(max(0, self.activation.findData(requested)))

    def change_activation(self):
        if self.radar_locked or self.learning is not None or self.calibrating:
            return
        self.config.profile.activation_button = self.activation.currentData()
        self.reconfigure()
        self.persist()

    def change_action(self):
        if self.radar_locked or self.selected == "Power":
            self.refresh_mapping()
            return
        self.config.profile.actions[self.selected] = self.action.currentData()
        self.reconfigure()
        self.persist()

    def forget_button(self):
        if self.radar_locked:
            return
        self.config.button_signatures.pop(self.selected, None)
        self.reconfigure()
        self.refresh_mapping()
        self.persist()

    def advance_learning(self):
        if self.collect is not None or self.calibrating or self.radar_locked:
            return
        if self.learning is None:
            self.stop_local_output()
            self.learning = []
            self.update_radar_controls()
            self.cancel_learn.setEnabled(True)
            self.learning_mode.setEnabled(False)
            self.clear_signature.setEnabled(False)
        self.learn_button.setEnabled(False)
        self.collect = []
        pulse = self.learning_mode.currentIndex() == 1
        if pulse and len(self.learning) % 2:
            prompt = "Snimanje · aktivirajte fizičku tipku jednom sada."
        else:
            prompt = "Snimanje · držite trenutno stanje tipke."
        self.learning_help.setText(prompt)
        self.collect_timer.start(2200 if pulse else 1100)

    def abort_learning(self):
        self.collect_timer.stop()
        self.collect = self.learning = None
        self.learn_button.setText("Uči tipku")
        self.learn_button.setEnabled(True)
        self.cancel_learn.setEnabled(False)
        self.learning_mode.setEnabled(True)
        self.clear_signature.setEnabled(True)
        self.update_radar_controls()
        self.learning_help.setText("Za prvo snimanje ostavite tipku otpuštenu.")

    def set_calibrating(self, enabled):
        self.calibrating = enabled
        if enabled:
            self.stop_local_output()
        self.calibrate_button.setEnabled(not enabled)
        self.cancel_calibration.setEnabled(enabled)
        self.update_radar_controls()

    def start_calibration(self):
        if self.learning is not None or self.calibrating or self.radar_locked:
            return
        self.set_calibrating(True)
        self.guide_button.setEnabled(False)
        self.calibration.setText("Snimam mirovanje. Ostavi daljinski na stolu.")
        self.collect = []
        self.collect_timer.start(3500)

    def guide_motion(self):
        if self.learning is not None or self.collect is not None or self.radar_locked:
            return
        if self.motion_phases is None:
            if self.calibrating:
                return
            self.motion_phases = {}
            self.set_calibrating(True)
        index = len(self.motion_phases)
        _, duration, prompt = MOTION_GUIDE[index]
        self.guide_button.setEnabled(False)
        self.calibration.setText(f"{index + 1}/5 · Snimam · {prompt}")
        self.collect = []
        self.collect_timer.start((duration + 1) * 1000)

    def abort_calibration(self):
        self.collect_timer.stop()
        self.collect = self.motion_phases = None
        self.set_calibrating(False)
        self.guide_button.setText("Vođena kalibracija")
        self.guide_button.setEnabled(True)
        self.load_motion()

    def finish_calibration(self, samples):
        motion = self.config.profile.motion
        report_text = None
        if self.motion_phases is not None:
            name = MOTION_GUIDE[len(self.motion_phases)][0]
            self.motion_phases[name] = samples
            if len(self.motion_phases) < len(MOTION_GUIDE):
                index = len(self.motion_phases)
                self.calibration.setText(f"{index + 1}/5 · {MOTION_GUIDE[index][2]} "
                                         "Klikni „Snimi korak“, pa izvedi pokret.")
                self.guide_button.setText("Snimi korak")
                self.guide_button.setEnabled(True)
                return
            try:
                x, y, bias, noise = identify_axes(self.motion_phases)
                motion = replace(motion, horizontal=x.axis, vertical=y.axis,
                                 invert_x=x.invert, invert_y=y.invert, bias=bias, noise=noise,
                                 guided=True, calibrated=True)
                report_text = f"Pronađene ose C{x.axis + 1} / C{y.axis + 1} · odziv {x.strength:.0f} / {y.strength:.0f}"
            except ValueError as exc:
                self.abort_calibration()
                self.calibration.setText(str(exc))
                return
        else:
            try:
                bias, noise = measure_rest([r.channels for r in samples if r.channels is not None],
                                           (motion.horizontal, motion.vertical))
                motion = replace(motion, bias=bias, noise=noise, calibrated=True)
            except ValueError as exc:
                self.abort_calibration()
                self.calibration.setText(str(exc))
                return
        self.config.profile.motion = motion
        self.reconfigure()
        self.abort_calibration()
        if not self.persist():
            self.calibration.setText("Kalibracija važi za ovu sesiju.")
        elif report_text:
            self.calibration.setText(report_text)

    def recenter_cursor(self):
        if self.radar_locked:
            return
        self.engine.pointer.reset()
        if QApplication.platformName() != "xcb":
            self.air_status.setText("Centriranje kursora je dostupno u X11 sesiji.")
            return
        screen = QApplication.screenAt(QCursor.pos()) or self.screen()
        QCursor.setPos(screen.geometry().center())
        self.update_air_status()

    def finish_samples(self):
        samples, self.collect = self.collect, None
        if self.learning is not None:
            self.learning.append(samples)
            count = len(self.learning)
            if count < 4:
                if count % 2 and self.learning_mode.currentIndex() == 1:
                    step = "pokrenite snimanje pa jednom aktivirajte tipku"
                else:
                    step = "držite fizičku tipku" if count % 2 else "otpustite fizičku tipku"
                self.learning_help.setText(f"Korak {count + 1}/4 · {step}, pa pokrenite snimanje.")
                self.learn_button.setText("Snimi naredno stanje")
                self.learn_button.setEnabled(True)
                return
            learner = learn_pulse if self.learning_mode.currentIndex() == 1 else learn
            candidates = learner(self.learning)
            self.abort_learning()
            if len(candidates) == 1 and not any(
                    name != self.selected and sig == candidates[0]
                    for name, sig in self.config.button_signatures.items()):
                self.config.button_signatures[self.selected] = candidates[0]
                self.reconfigure()
                self.refresh_mapping()
                self.persist()
                self.learning_help.setText("Potpis spremljen. Provjerite označavanje tipke.")
                self.next_button_plan()
            else:
                self.learning_help.setText("Potpis nije jednoznačan. Snimite RAW i pregledajte izvještaje.")
        elif self.calibrating:
            self.finish_calibration(samples)

    def load_motion(self):
        self.loading_motion = True
        motion = self.config.profile.motion
        self.motion_preset.setCurrentIndex(self.motion_preset.findData(motion.preset))
        self.horizontal.setCurrentIndex(motion.horizontal)
        self.vertical.setCurrentIndex(motion.vertical)
        self.invert_x.setChecked(motion.invert_x)
        self.invert_y.setChecked(motion.invert_y)
        self.sensitivity.setValue(motion.sensitivity)
        self.deadzone.setValue(motion.deadzone)
        self.smoothing.setValue(motion.smoothing)
        self.loading_motion = False
        if not self.calibrating:
            status = "Vođena kalibracija spremljena" if motion.guided else "Nulta tačka spremljena"
            self.calibration.setText(status if motion.calibrated else "Čeka kalibraciju")
        self.update_air_status()
        self.update_motion_diagnostics()

    def motion_changed(self):
        if self.loading_motion:
            return
        if self.calibrating or self.radar_locked:
            self.load_motion()
            return
        motion = self.config.profile.motion
        horizontal, vertical = self.horizontal.currentIndex(), self.vertical.currentIndex()
        if horizontal == vertical:
            if self.sender() is self.horizontal:
                vertical = motion.horizontal
            else:
                horizontal = motion.vertical
        same_axes = (horizontal, vertical) == (motion.horizontal, motion.vertical)
        self.config.profile.motion = replace(
            motion, preset=self.motion_preset.currentData(), horizontal=horizontal, vertical=vertical,
            invert_x=self.invert_x.isChecked(), invert_y=self.invert_y.isChecked(),
            sensitivity=self.sensitivity.value(), deadzone=self.deadzone.value(),
            smoothing=self.smoothing.value(),
            calibrated=motion.calibrated and same_axes, guided=motion.guided and same_axes,
        )
        self.reconfigure()
        self.load_motion()
        self.persist()

    def update_motion_diagnostics(self):
        pointer = self.engine.pointer
        motion = pointer.settings
        if not motion.calibrated:
            self.motion_diagnostics.setText("Šum i odstupanje nule biće prikazani nakon kalibracije.")
            return
        axes = " · ".join(
            f"C{axis + 1}: nula {bias:.2f}, šum {noise:.2f}, mrtva zona {zone:.2f}"
            for axis, bias, noise, zone in zip(pointer.axes, pointer.bias, pointer.noise, pointer.deadzones)
        )
        if pointer.stationary:
            state = "Potvrđeno mirovanje"
        elif pointer.at is None:
            state = "Čeka pokret"
        else:
            state = "Obrada paketa"
        self.motion_diagnostics.setText(
            f"{axes} (sirove jedinice)\n{state} · vremenski prekidi {pointer.gaps} "
            f"· skokovi kandidata brojača {pointer.counter_gaps}"
        )

    def toggle_record(self):
        if self.record:
            self.finish_record()
            return
        path, _ = QFileDialog.getSaveFileName(self, "Snimi RAW HID izvještaje", "mr15ra.jsonl",
                                              "JSON Lines (*.jsonl)",
                                              options=QFileDialog.DontConfirmOverwrite)
        if path:
            try:
                self.record = Capture(path, self.layouts)
            except OSError as exc:
                self.message.setText(f"Snimanje · {exc}")
                return
            self.capture_button.setText("Zaustavi snimanje")

    def finish_record(self):
        try:
            if self.record:
                count = sum(self.record.counts.values())
                self.record.handle.close()
                self.message.setText(f"Snimanje završeno · {count} paketa.")
        except OSError as exc:
            self.message.setText(f"Snimanje · {exc}")
        finally:
            self.record = None
            self.capture_button.setText("Snimi JSONL")

    def receive(self, kind, value):
        if self.sender() is not self.worker:
            return
        try:
            changes = self.engine.consume(kind, value, motion=self.air.isChecked(),
                                          blocked=not self.main_power.isEnabled(), now=monotonic())
            if self.engine.take_air_toggle() and self.main_power.isEnabled():
                self.toggle_main_power(not self.main_power.isChecked())
        except OSError as exc:
            air_enabled = self.air.isChecked()
            self.stop_local_output()
            detail = self.output_error(exc)
            if air_enabled:
                self.air_status.setText(detail)
            self.message.setText(f"Lokalni izlaz · {detail}")
            changes = {}
        for button, down in changes.items():
            signature = self.config.button_signatures.get(button)
            widget = self.remote_buttons[button]
            if kind == "report" and signature and signature.pulse:
                self.highlight(widget, True)
                QTimer.singleShot(150, lambda key=widget: self.highlight(key, False))
            else:
                self.highlight(widget, down)
        if kind == "status":
            detail, mac, battery, connected = value
            self.connected_mac = mac if connected else None
            if not connected:
                self.compatible_packets = 0
                if self.radar.session:
                    self.radar.session.interrupt("Veza je prekinuta. Ponovo poveži isti daljinski i izaberi Nastavi.")
            self.refresh_radar_device()
            self.status.setText(detail)
            self.target.setText(mac or "Daljinski · auto")
            self.battery.setText("Baterija —" if battery is None else f"Baterija {battery}%")
            if not connected:
                if self.calibrating and self.collect is not None:
                    self.abort_calibration()
                    self.calibration.setText("Veza je prekinuta tokom kalibracije. Probudite daljinski i ponovite.")
                self.times.clear()
                self.clear_highlights()
        elif kind == "idle" and self.radar.session:
            session = self.radar.session
            if not session.paused and session.last_at is not None and value - session.last_at > 1.2:
                session.interrupt("Paketi su stali. Probudite daljinski i izaberite Nastavi.")
        elif kind == "notice":
            self.message.setText(value)
        elif kind == "descriptor":
            data, self.layouts = value
            self.compatible_packets = 0
            self.refresh_radar_device()
            lines = [f"{len(data)} B", ""]
            lines.extend(f"{item.kind:8} {f'0x{item.report_id:02X}' if item.report_id else '—'}"
                         f"  {item.bits:4} bita  {item.size:3} B"
                         for item in self.layouts)
            lines += ["", "RAW descriptor"]
            lines.extend(data[start:start + 16].hex(" ") for start in range(0, len(data), 16))
            self.descriptor.setPlainText("\n".join(lines))
            if self.record:
                self.record.layouts = self.layouts
        elif kind == "report":
            self.times.append(value.at)
            if value.channels is not None:
                self.chart.samples.append((value.at, value.channels))
                if (value.live_motion and self.compatible_packets < 25
                        and self.connected_mac and compatible_descriptor(self.layouts)):
                    self.compatible_packets += 1
                    if self.compatible_packets == 25:
                        self.refresh_radar_device()
                if value.live_motion:
                    self.radar.accept(value)
            self.counts[(value.report_id, len(value.data))] += 1
            self.packet.setText(f"0x{value.report_id:02X} · {len(value.data)} B · "
                                f"{value.classification(self.layouts)}")
            if self.started_at is None:
                self.started_at = value.at
            self.raw_queue.append(f"{value.at - self.started_at:9.3f} s  {value.data.hex(' ')}")
            if self.collect is not None and (self.learning is not None or value.live_motion):
                self.collect.append(value)
            if self.record:
                try:
                    tag = self.capture_tag.source_items[self.capture_tag.currentIndex()] if self.capture_tag.currentIndex() else None
                    self.record.write(value, tag)
                except OSError as exc:
                    self.finish_record()
                    self.message.setText(f"Snimanje · {exc}")

    def refresh(self):
        now = monotonic()
        while self.times and self.times[0] < now - 1:
            self.times.popleft()
        self.rate.setText(f"{len(self.times)} paketa/s")
        if self.raw_queue:
            self.raw.appendPlainText("\n".join(self.raw_queue))
            self.raw_queue.clear()
        if self.chart.samples:
            at, sample = self.chart.samples[-1]
            for index, (field, value) in enumerate(zip(self.channels, sample), 1):
                field.setText(f"C{index} {value:+d}" if now - at < 1 else f"C{index} —")
            self.chart.update()
        if self.tabs.currentIndex() == 2:
            self.update_motion_diagnostics()
        if self.tabs.currentIndex() == 3:
            self.report_counts.setPlainText("\n".join(
                f"0x{identifier:02X} · {size} B · {count} paketa"
                for (identifier, size), count in sorted(self.counts.items())
            ))

    def closeEvent(self, event):
        if self.registration and self.registration.isRunning():
            self.registration.requestInterruption()
            self.registration.wait()
        self.worker.stop.set()
        self.worker.wait()
        self.engine.close()
        self.finish_record()
        event.accept()


def launch(config, simulated):
    app = QApplication([])
    install_translators(app, config.language or i18n.detect(QLocale.system().uiLanguages()))
    app.setStyle("Fusion")
    app.setStyleSheet(THEME)
    window = Window(config, simulated)
    window.show()
    return app.exec()
