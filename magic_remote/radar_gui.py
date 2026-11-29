"""Qt kartica za radarsko mjerenje i verifikaciju."""
from math import cos, sin
from statistics import mean
from time import monotonic

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from .radar import DIRECTIONS, HIT_RADIUS, RadarSession, goal


class RadarCanvas(QWidget):
    def __init__(self):
        super().__init__()
        self.session = None
        self.setMinimumSize(260, 260)
        self.setAccessibleName("Radar sa osam ciljnih tačaka i internim kursorom")

    def sizeHint(self):
        return QSize(440, 440)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#071610"))
        scale = min(self.width(), self.height()) / 414
        p.translate(self.width() / 2, self.height() / 2)
        p.scale(scale, scale)
        origin = QPointF(0, 0)
        background = QRadialGradient(origin, 199)
        background.setColorAt(0., QColor("#133d29"))
        background.setColorAt(1., QColor("#081a12"))
        p.setPen(Qt.NoPen)
        p.setBrush(background)
        p.drawEllipse(origin, 199, 199)
        p.setBrush(Qt.NoBrush)
        for radius in (50, 100, 150, 197):
            p.setPen(QPen(QColor("#37875b" if radius == 197 else "#245c41"), 1))
            p.drawEllipse(origin, radius, radius)
        p.setPen(QPen(QColor("#3c9866"), 1))
        p.drawLine(QPointF(-197, 0), QPointF(197, 0))
        p.drawLine(QPointF(0, -197), QPointF(0, 197))
        for degrees in range(60):
            theta = degrees * .104719755
            inner = 189 if degrees % 5 == 0 else 194
            p.drawLine(QPointF(inner*cos(theta), inner*sin(theta)), QPointF(197*cos(theta), 197*sin(theta)))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#98f7ab"))
        p.drawEllipse(origin, 4, 4)

        session = self.session
        active = session.target if session else None
        verified = bool(session and session.fit)
        completed = 0
        if session:
            entering_verification = verified and not session.hits and session.stage == "return"
            completed = (len(session.hits) if verified and not entering_verification
                         else max(0, len(session.phases) - 1))
        for index in range(len(DIRECTIONS)):
            x, y = goal(index)
            point = QPointF(x, y)
            selected = active == index
            if selected:
                pulse = .5 + .5 * sin(monotonic() * 5)
                p.setPen(QPen(QColor(97, 248, 153, int(75 + 90*pulse)), 2))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(point, HIT_RADIUS + 3 + 7*pulse, HIT_RADIUS + 3 + 7*pulse)
            p.setPen(QPen(QColor("#7df6a1" if selected else "#45956a"), 1.5 if selected else 1))
            p.setBrush(QColor("#215c39" if selected else "#122f20"))
            p.drawEllipse(point, HIT_RADIUS, HIT_RADIUS)
            if index < completed:
                p.setPen(QPen(QColor("#9affb5"), 2.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawLine(QPointF(x - 8, y), QPointF(x - 2, y + 6))
                p.drawLine(QPointF(x - 2, y + 6), QPointF(x + 9, y - 7))
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#96ffac" if selected else "#54ac77"))
                p.drawEllipse(point, 3, 3)
        if verified:
            trail = tuple(session.trail)
            for i, (a, b) in enumerate(zip(trail, trail[1:]), 1):
                p.setPen(QPen(QColor(150, 255, 179, 20 + 130*i//len(trail)), 1.8))
                p.drawLine(QPointF(*a), QPointF(*b))
            x, y = session.cursor
            p.setPen(QPen(QColor("#f0ffee"), 2))
            p.setBrush(QColor("#66ff92"))
            p.drawEllipse(QPointF(x, y), 5, 5)


class RadarPane(QWidget):
    started = Signal()
    cancelled = Signal()
    saved = Signal(object)
    completed = Signal()
    register_requested = Signal()
    teach_requested = Signal()
    restore_requested = Signal()

    def __init__(self, simulated=False):
        super().__init__()
        self.session = None
        self.compatible = simulated
        self.device_hint = "Demo" if simulated else "Čekam kompatibilan HID uređaj."
        self.busy = False
        self.ready_to_teach = False
        self.radar_total = 17
        self.can_restore = False
        self.pending_device = False
        self.canvas = RadarCanvas()
        layout = QVBoxLayout(self)
        self.device = QLabel(self.device_hint)
        self.device.setObjectName("muted")
        self.device.setWordWrap(True)
        layout.addWidget(self.device)
        self.instruction = QLabel()
        self.instruction.setWordWrap(True)
        layout.addWidget(self.instruction)
        layout.addWidget(self.canvas, 1)
        self.progress = QProgressBar(maximum=17)
        self.progress.setFormat("%v / %m")
        self.progress.setStyleSheet(
            "QProgressBar {border: 1px solid #347451; border-radius: 5px; text-align: center;"
            "background: #10251b; color: #e4ffec;} "
            "QProgressBar::chunk {background: #28734b; border-radius: 4px;}"
        )
        layout.addWidget(self.progress)
        self.diagnostics = QLabel()
        self.diagnostics.setObjectName("muted")
        self.diagnostics.setWordWrap(True)
        self.diagnostics.setMinimumHeight(34)
        layout.addWidget(self.diagnostics)
        row = QHBoxLayout()
        self.start_button = QPushButton("Pokreni")
        self.pause_button = QPushButton("Pauziraj")
        self.retry_button = QPushButton("Ponovi korak")
        self.cancel_button = QPushButton("Otkaži")
        self.save_button = QPushButton("Sačuvaj")
        for button in (self.start_button, self.pause_button, self.retry_button,
                       self.cancel_button, self.save_button):
            row.addWidget(button)
        layout.addLayout(row)
        actions = QHBoxLayout()
        self.register_button = QPushButton("Registruj novi daljinski")
        self.register_button.setEnabled(not simulated)
        self.teach_button = QPushButton("Programiraj tipke")
        actions.addWidget(self.register_button)
        actions.addWidget(self.teach_button)
        self.restore_button = QPushButton("Vrati prethodni profil")
        actions.addWidget(self.restore_button)
        actions.addStretch()
        layout.addLayout(actions)
        self.simulated = simulated
        self.start_button.clicked.connect(self.started)
        self.pause_button.clicked.connect(self.toggle_pause)
        self.retry_button.clicked.connect(self.retry)
        self.cancel_button.clicked.connect(self.cancelled)
        self.save_button.clicked.connect(self.save)
        self.register_button.clicked.connect(self.register_requested)
        self.teach_button.clicked.connect(self.teach_requested)
        self.restore_button.clicked.connect(self.restore_requested)
        self.timer = QTimer(self, interval=34)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def begin(self, settings):
        self.session = self.canvas.session = RadarSession(settings)
        self.radar_total = self.session.total
        self.ready_to_teach = False
        self.refresh()

    def clear(self, saved=False):
        self.session = self.canvas.session = None
        self.ready_to_teach = saved
        self.refresh()

    def save(self):
        if self.session and self.session.stage == "complete":
            self.saved.emit(self.session.fit.settings)

    def toggle_pause(self):
        if self.session and (self.compatible or not self.session.paused):
            self.session.pause()
            self.refresh()

    def retry(self):
        if self.session and self.compatible:
            self.session.repeat()
            self.session.paused = False
            self.refresh()

    def accept(self, report):
        session = self.session
        if not session or not self.compatible:
            return
        previous = session.cursor
        result = session.feed(report)
        if session.cursor != previous:
            self.canvas.update()
        if result:
            QApplication.beep()
            self.refresh()
            if session.stage == "complete":
                self.completed.emit()

    def refresh(self):
        session = self.session
        active = session is not None
        complete = active and session.stage == "complete"
        self.device.setText(self.device_hint)
        self.start_button.setEnabled(self.compatible and not active and not self.busy)
        self.pause_button.setEnabled(active and session.stage not in ("failed", "complete")
                                     and (self.compatible or not session.paused))
        self.pause_button.setText("Nastavi" if active and session.paused else "Pauziraj")
        self.retry_button.setEnabled(active and not complete and self.compatible)
        self.cancel_button.setEnabled(active or self.busy or self.pending_device)
        self.save_button.setEnabled(complete and not self.simulated)
        self.register_button.setEnabled(not active and not self.busy and not self.pending_device and not self.simulated)
        self.teach_button.setEnabled(self.ready_to_teach and not active and not self.busy)
        self.restore_button.setEnabled(self.can_restore and not active and not self.busy and not self.pending_device)
        heading = ("Profil je sačuvan. Možeš programirati tipke." if self.ready_to_teach else
                   "Kalibriši daljinski u osam smjerova i provjeri rad internog kursora.")
        text = session.instruction if active else heading
        if active and session.stage == "verify" and session.inside and not session.paused:
            elapsed = session.inside[-1][0] - session.inside[0][0]
            text += f"  ·  Zadržavanje {int(elapsed * 1000)} / 800 ms"
        self.instruction.setText(text)
        self.progress.setMaximum(self.radar_total)
        self.progress.setValue(session.progress if active else (self.radar_total if self.ready_to_teach else 0))
        if active and session.fit:
            fit = session.fit
            text = (f"Ose C{fit.settings.horizontal + 1}{'−' if fit.settings.invert_x else '+'} / "
                    f"C{fit.settings.vertical + 1}{'−' if fit.settings.invert_y else '+'} "
                    f"· osjetljivost {fit.settings.sensitivity:.2f} · mrtva zona {fit.settings.deadzone}")
            if fit.drift is not None:
                text += f"\nDrift {fit.drift:.2f} px/s · otklon H→V {fit.cross_x:.0%}, V→H {fit.cross_y:.0%}"
            if session.hits:
                hits = session.hits
                text += (f"\nKvalitet {session.quality}/100 · odstupanje {mean(x.error for x in hits):.1f} px"
                         f" · podrhtavanje {mean(x.jitter for x in hits):.1f} px"
                         f" · pogađanje {mean(x.seconds for x in hits):.1f} s")
            self.diagnostics.setText(text)
        else:
            self.diagnostics.setText("")
        if self.isVisible():
            self.canvas.update()
