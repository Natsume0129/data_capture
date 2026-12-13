import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from experiment.ui import Window
from experiment.prompts import PROMPTS

class FakeCamera:
    show_preview = True
    early_stops = 0
    def finish_early(self):
        self.early_stops += 1
    def stats(self):
        return dict(ready=True, width=640, height=480, measured_fps=10)
    def record(self, path):
        path.write_bytes(b'test clip')
    def stop(self):
        return True
    def abort(self):
        pass

class UITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_full_workflow_in_both_languages(self):
        for lang in ('zh', 'ja', 'en'):
            with self.subTest(lang=lang), tempfile.TemporaryDirectory() as root, patch('experiment.ui.devices', return_value=[]):
                window = Window(root, lang)
                window.camera = FakeCamera()
                window.name.setText('participant')
                self.assertEqual(window.n.value(), 75)
                self.assertEqual(window.n.maximum(), 75)
                window.heard.setChecked(True)
                window.show()
                window.poll()
                self.assertTrue(window.buttons['start'].isEnabled())
                window.start()
                self.app.processEvents()
                self.assertEqual(window.state, 'intro')
                for i in range(75):
                    window.advance()
                    self.assertEqual(window.state, 'requirements')
                    self.assertEqual(window.stimulus.body, PROMPTS[lang][i])
                    self.assertFalse(window.preparation.isActive())
                    window.advance()
                    self.assertEqual(window.state, 'prepare')
                    window.preparation.stop()
                    window.record()
                    self.assertEqual(window.state, 'recording')
                    window.advance()
                    self.assertEqual(window.state, 'recording')
                    window.clip_done(dict(valid=True, duration_ms=10000))
                    self.assertEqual(window.state, 'done' if i == 74 else 'rest')
                    clip = window.session.data['clips'][-1]
                    self.assertEqual(clip['prompt_id'], i + 1)
                    self.assertEqual(clip['prompt_text'], PROMPTS[lang][i])
                self.assertEqual(window.session.data['status'], 'complete')
                self.assertEqual(len(list(window.session.path.glob('*/*.mp4'))), 75)
                window.advance()
                self.assertEqual(window.state, 'setup')
                window.close()

    def test_keyboard_space_advances_once(self):
        with tempfile.TemporaryDirectory() as root, patch('experiment.ui.devices', return_value=[]):
            w = Window(root)
            w.camera = FakeCamera()
            w.name.setText('keyboard')
            w.heard.setChecked(True)
            w.show()
            w.start()
            w.activateWindow()
            self.app.processEvents()
            QTest.keyClick(w, Qt.Key.Key_Space)
            self.app.processEvents()
            self.assertEqual(w.state, 'requirements')
            QTest.keyClick(w, Qt.Key.Key_Space)
            self.assertEqual(w.state, 'prepare')
            QTest.keyClick(w, Qt.Key.Key_Space)
            self.assertEqual(w.state, 'prepare')
            w.preparation.stop()
            w.record()
            QTest.keyClick(w, Qt.Key.Key_Space)
            self.assertEqual(w.camera.early_stops, 1)
            w.clip_done(dict(valid=True, duration_ms=2500, end_reason='space'))
            self.assertEqual(w.state, 'rest')
            self.assertEqual(w.index, 1)
            self.assertEqual(w.session.data['clips'][0]['duration_ms'], 2500)
            w.state = 'error'
            w.close()

    def test_bad_clip_does_not_enter_category(self):
        with tempfile.TemporaryDirectory() as root, patch('experiment.ui.devices', return_value=[]):
            w = Window(root)
            w.camera = FakeCamera()
            w.name.setText('bad-rate')
            w.heard.setChecked(True)
            w.start()
            w.advance()
            w.advance()
            w.preparation.stop()
            w.record()
            w.clip_done(dict(valid=False))
            self.assertEqual(w.state, 'error')
            self.assertEqual(w.session.data['status'], 'failed')
            self.assertFalse(list((w.session.path/'expression').glob('*.mp4')))
            self.assertEqual(len(list((w.session.path/'_incomplete').glob('*.mp4'))), 1)
            w.close()
