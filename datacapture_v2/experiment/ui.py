from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton, QSpinBox,
    QStackedWidget, QVBoxLayout, QWidget)

from .camera import Camera, Tone, devices
from .content import TEXT, INTRO, NAMES
from .prompts import PROMPT_COUNT
from .session import Session, valid_name

STYLE = '''
QWidget { background: #101925; color: #edf2f7; font-family: "Microsoft YaHei", "Yu Gothic UI"; font-size: 17px; }
QLineEdit, QSpinBox, QComboBox { background: #1c2b3d; border: 1px solid #405168; border-radius: 6px; padding: 9px; }
QPushButton { background: #263d54; border: 1px solid #486078; border-radius: 7px; padding: 11px 20px; }
QPushButton:hover { background: #355775; } QPushButton:disabled { color: #768395; background: #1b2633; }
QPushButton#primary { background: #187d79; font-weight: bold; } QLabel#muted { color: #9fafc3; }
QCheckBox { padding: 8px; } QMessageBox QLabel { font-size: 16px; }
'''

class Stimulus(QWidget):
    def __init__(self):
        super().__init__()
        self.heading = self.body = self.footer = self.progress = ''
        self.cross = True
        self.intro = False

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        size = max(17, min(28, int(h / 33)))
        p.setPen(QColor('#9fafc3'))
        p.setFont(QFont('Microsoft YaHei', 13))
        p.drawText(32, 30, self.progress)
        p.setPen(QColor('#edf2f7'))
        p.setFont(QFont('Microsoft YaHei', size + 8, QFont.Weight.Bold))
        p.drawText(40, int(h * .08), w-80, int(h*.10), Qt.AlignmentFlag.AlignCenter, self.heading)
        if self.intro:
            rect = (int(w*.07), int(h*.19), int(w*.86), int(h*.64))
        else:
            rect = (int(w*.10), int(h*.19), int(w*.8), int(h*.27))
        flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
        body_size = size
        while body_size > 10:
            font = QFont('Microsoft YaHei', body_size)
            if QFontMetrics(font).boundingRect(0, 0, rect[2], 10000, flags, self.body).height() <= rect[3]:
                break
            body_size -= 1
        p.setFont(QFont('Microsoft YaHei', body_size))
        p.drawText(*rect, flags, self.body)
        if self.cross:
            p.setPen(QPen(QColor('#e9f1f8'), 3))
            p.drawLine(w//2-16, h//2, w//2+16, h//2)
            p.drawLine(w//2, h//2-16, w//2, h//2+16)
        p.setPen(QColor('#91d6ca'))
        p.setFont(QFont('Microsoft YaHei', size))
        p.drawText(int(w*.08), int(h*.85), int(w*.84), int(h*.11),
                   Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.footer)

class Window(QMainWindow):
    def __init__(self, root, language='zh'):
        super().__init__()
        self.root = Path(root)
        self.lang = language
        self.camera = None
        self.session = None
        self.index = 0
        self.state = 'setup'
        self.closing = False
        (self.root / '.runtime').mkdir(exist_ok=True)
        self.tone = Tone(self.root / '.runtime' / 'cue.wav')
        self.setStyleSheet(STYLE)
        self.resize(1180, 850)
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self.setup = QWidget()
        self.stack.addWidget(self.setup)
        layout = QVBoxLayout(self.setup)
        layout.setContentsMargins(36, 24, 36, 24)
        row = QHBoxLayout()
        self.title = QLabel()
        self.title.setFont(QFont('Microsoft YaHei', 24, QFont.Weight.Bold))
        row.addWidget(self.title, 1)
        self.language = QComboBox()
        self.language.addItem('中文', 'zh')
        self.language.addItem('日本語', 'ja')
        self.language.addItem('English', 'en')
        self.language.setCurrentIndex(self.language.findData(language))
        self.language.currentIndexChanged.connect(self.translate)
        row.addWidget(self.language)
        layout.addLayout(row)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(220)
        self.preview.setStyleSheet('background: #080e17; border-radius: 8px;')
        layout.addWidget(self.preview, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        form = QFormLayout()
        self.labels = {}
        self.name = QLineEdit()
        self.n = QSpinBox()
        self.n.setRange(1, PROMPT_COUNT)
        self.n.setValue(PROMPT_COUNT)
        self.device = QComboBox()
        self.output = QLineEdit(str(self.root / 'data'))
        self.buttons = {}
        def button(key, callback):
            b = QPushButton()
            b.clicked.connect(callback)
            self.buttons[key] = b
            return b
        for key, widget in [('name', self.name), ('n', self.n), ('camera', self.device), ('folder', self.output)]:
            label = QLabel()
            self.labels[key] = label
            if key in ('camera', 'folder'):
                r = QHBoxLayout()
                r.addWidget(widget, 1)
                r.addWidget(button('refresh' if key == 'camera' else 'browse', self.refresh if key == 'camera' else self.browse))
                form.addRow(label, r)
            else:
                form.addRow(label, widget)
        layout.addLayout(form)
        row = QHBoxLayout()
        row.addWidget(button('open', self.open_camera))
        row.addWidget(button('sound', self.test_sound))
        self.heard = QCheckBox()
        row.addWidget(self.heard)
        layout.addLayout(row)
        self.hint = QLabel()
        self.hint.setObjectName('muted')
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        start = button('start', self.start)
        start.setObjectName('primary')
        start.setEnabled(False)
        layout.addWidget(start)
        self.stimulus = Stimulus()
        self.stack.addWidget(self.stimulus)
        self.space = QShortcut(QKeySequence('Space'), self)
        self.space.setAutoRepeat(False)
        self.space.activated.connect(self.advance)
        self.escape = QShortcut(QKeySequence('Escape'), self)
        self.escape.setAutoRepeat(False)
        self.escape.activated.connect(self.escape_pressed)
        self.monitor = QTimer(self)
        self.monitor.timeout.connect(self.poll)
        self.monitor.start(300)
        self.preparation = QTimer(self)
        self.preparation.setSingleShot(True)
        self.preparation.timeout.connect(self.record)
        self.translate()
        self.refresh()

    def tr(self, key):
        return TEXT[self.lang][key]

    def translate(self):
        self.lang = self.language.currentData()
        self.setWindowTitle(self.tr('title'))
        self.title.setText(self.tr('setup'))
        for key, label in self.labels.items():
            label.setText(self.tr(key))
        for key, button in self.buttons.items():
            button.setText(self.tr(key))
        self.heard.setText(self.tr('heard'))
        self.hint.setText(self.tr('hint'))
        if not self.camera:
            self.status.setText(self.tr('waiting'))
            self.preview.setText(self.tr('preview'))

    def refresh(self):
        self.device.clear()
        try:
            for device in devices():
                self.device.addItem(str(device.name), device)
            for i in range(self.device.count()):
                if 'c920' in self.device.itemText(i).lower():
                    self.device.setCurrentIndex(i)
                    break
        except Exception as exc:
            self.message(str(exc))

    def browse(self):
        path = QFileDialog.getExistingDirectory(self, self.tr('folder'), self.output.text())
        if path:
            self.output.setText(path)

    def test_sound(self):
        try:
            self.tone.play()
        except Exception as exc:
            self.message(str(exc))

    def message(self, text):
        QMessageBox.warning(self, self.tr('error'), text)

    def stop_camera(self):
        if self.camera:
            if not self.camera.stop():
                self.message('The camera driver is not responding. Disconnect the device and try again.' if self.lang == 'en' else
                             '摄像头驱动未响应，请断开设备后重试。\nカメラが応答しません。接続を外して再試行してください。')
                return False
            self.camera = None
        return True

    def open_camera(self):
        if not self.stop_camera():
            return
        device = self.device.currentData()
        if device is None:
            self.message(self.tr('waiting'))
            return
        self.camera = Camera(device, self.tone)
        self.camera.preview.connect(self.show_frame)
        self.camera.failed.connect(self.failure)
        self.camera.completed.connect(self.clip_done)
        self.status.setText(self.tr('waiting'))
        self.camera.start()

    def show_frame(self, image):
        if self.state == 'setup':
            self.preview.setPixmap(QPixmap.fromImage(image).scaled(self.preview.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                                 Qt.TransformationMode.SmoothTransformation))

    def poll(self):
        if self.state != 'setup':
            return
        info = self.camera.stats() if self.camera else None
        ready = bool(info and info['ready'])
        self.buttons['start'].setEnabled(ready and self.heard.isChecked() and bool(self.name.text()))
        if info:
            self.status.setText(f"{self.tr('good' if ready else 'low')}  ·  {info['width']} × {info['height']}  ·  "
                                f"{info['measured_fps']:.1f} fps")

    def start(self):
        if not valid_name(self.name.text()):
            self.message(self.tr('invalid'))
            return
        if not self.camera or not self.camera.stats()['ready'] or not self.heard.isChecked():
            return
        try:
            self.session = Session(self.output.text(), self.name.text(), self.n.value(), self.lang, self.camera.stats())
        except FileExistsError:
            self.message(self.tr('exists'))
            return
        except Exception as exc:
            self.message(str(exc))
            return
        self.index = 0
        self.camera.show_preview = False
        self.stack.setCurrentWidget(self.stimulus)
        self.showFullScreen()
        self.state = 'intro'
        self.display(self.tr('intro'), INTRO[self.lang], self.tr('space'), intro=True)

    def display(self, heading='', body='', footer='', intro=False):
        s = self.stimulus
        s.heading, s.body, s.footer = heading, body, footer
        s.intro = intro
        s.cross = not intro
        s.progress = ''
        if self.session and self.state not in ('intro', 'done', 'error'):
            category, rep = self.session.trials[self.index]
            s.progress = self.tr('progress').format(current=self.index+1, total=len(self.session.trials), rep=rep, n=self.n.value())
        s.update()

    def requirements(self):
        self.state = 'requirements'
        category, rep = self.session.trials[self.index]
        self.display(NAMES[self.lang][category], self.session.prompts[self.index]['prompt_text'], self.tr('space'))

    def advance(self):
        if self.state in ('intro', 'rest'):
            self.requirements()
        elif self.state == 'requirements':
            self.state = 'prepare'
            self.display(body=self.tr('prepare'))
            self.preparation.start(2000)
        elif self.state == 'recording':
            self.camera.finish_early()
        elif self.state in ('done', 'error'):
            self.back()

    def record(self):
        if self.state != 'prepare':
            return
        try:
            self.state = 'recording'
            self.display(footer=self.tr('record'))
            self.camera.record(self.session.pending_path(self.index))
        except Exception as exc:
            self.failure(str(exc))

    def clip_done(self, report):
        if self.state != 'recording':
            return
        if not report['valid']:
            self.failure(self.tr('retry'))
            return
        try:
            self.session.accept(self.index, report)
            self.index += 1
            if self.index == len(self.session.trials):
                self.session.finish('complete')
                self.state = 'done'
                self.display(self.tr('done'), self.tr('saved').format(total=self.index) + '\n' + str(self.session.path),
                             self.tr('space'), intro=True)
            else:
                self.state = 'rest'
                self.display(body=self.tr('rest'), footer=self.tr('space'))
        except Exception as exc:
            self.failure(str(exc))

    def failure(self, detail):
        self.preparation.stop()
        if self.camera:
            self.camera.abort()
        if self.session and self.state not in ('setup', 'done', 'error'):
            try:
                self.session.data['error'] = detail
                self.session.finish('failed')
            except OSError:
                pass
            self.state = 'error'
            self.display(self.tr('failure'), detail, self.tr('space'), intro=True)
        else:
            self.message(self.tr('failure') + '\n' + detail)

    def back(self):
        self.state = 'setup'
        self.session = None
        if self.camera:
            self.camera.show_preview = True
        self.stack.setCurrentWidget(self.setup)
        self.showNormal()

    def escape_pressed(self):
        if self.state in ('done', 'error'):
            self.back()
        else:
            self.close()

    def closeEvent(self, event):
        if self.state not in ('setup', 'done', 'error'):
            # Pause the upcoming cue while asking; recording itself keeps its timed boundary.
            preparing = self.state == 'prepare'
            self.preparation.stop()
            result = QMessageBox.question(self, self.tr('exit'), self.tr('abort'),
                                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                          QMessageBox.StandardButton.No)
            if result != QMessageBox.StandardButton.Yes:
                if preparing and self.state == 'prepare':
                    self.preparation.start(2000)
                event.ignore()
                return
        self.preparation.stop()
        if not self.stop_camera():
            event.ignore()
            return
        if self.session and self.session.data['status'] == 'running':
            try:
                self.session.finish('aborted')
            except OSError as exc:
                self.message(str(exc))
        event.accept()

def run(root, language):
    # Select Fusion during construction: loading the native Windows style can
    # block startup on this workstation before setStyle() can be called.
    app = QApplication.instance() or QApplication(['expression-capture', '-style', 'Fusion'])
    window = Window(root, language)
    window.show()
    return app.exec()
