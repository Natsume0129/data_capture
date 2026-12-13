import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import av
import numpy as np
from PySide6.QtWidgets import QApplication
from experiment.camera import Camera
from experiment.content import ORDER, TEXT, NAMES, DESCRIPTIONS
from experiment.session import Session, valid_name
from experiment.video_recorder import TimestampedVideoWriter
from experiment.prompts import PROMPTS

class Tests(unittest.TestCase):
    def test_early_stop_saves_actual_duration_once_and_ignores_old_timer(self):
        with tempfile.TemporaryDirectory() as root:
            tone = Mock()
            c = Camera(SimpleNamespace(), tone)
            path = Path(root)/'early.mp4'
            writer = TimestampedVideoWriter(path, 320, 180, 30, 100)
            frame = np.zeros((180, 320, 3), dtype=np.uint8)
            c.clip_times = [100+i/30 for i in range(75)]
            for t in c.clip_times:
                writer.write_frame(frame, t)
            c.writer, c.deadline, c.timer = writer, 110, Mock()
            reports = []
            c.completed.connect(reports.append)
            with patch('experiment.camera.monotonic', return_value=102.5):
                c.finish_early()
                c.finish_early()
                c._finish(writer)
            self.assertEqual(len(reports), 1)
            self.assertEqual(reports[0]['duration_ms'], 2500)
            self.assertEqual(reports[0]['end_reason'], 'space')
            self.assertAlmostEqual(reports[0]['measured_fps'], 30)
            tone.play.assert_called_once()
            c.timer.cancel.assert_called_once()
            with av.open(str(path)) as container:
                stream = container.streams.video[0]
                self.assertEqual(float(stream.duration * stream.time_base), 2.5)
            next_writer = Mock()
            c.writer = next_writer
            c._finish(writer)
            self.assertIs(c.writer, next_writer)
            next_writer.finish.assert_not_called()
            c.writer = None

    def test_prompt_catalog_and_limits(self):
        for language in ('zh', 'ja', 'en'):
            self.assertEqual(len(PROMPTS[language]), 75)
            self.assertEqual(len(set(PROMPTS[language])), 75)
        with tempfile.TemporaryDirectory() as root:
            for n in (0, 76):
                with self.assertRaises(ValueError):
                    Session(root, 'invalid', n, 'zh', {})
            s = Session(root, 'short', 2, 'ja', {})
            self.assertEqual([p['prompt_text'] for p in s.prompts], list(PROMPTS['ja'][:2]))

    def test_session_order_count_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as root:
            s = Session(root, '被験者01', 2, 'ja', {})
            self.assertEqual(s.trials, [('expression', 1), ('expression', 2)])
            for i in range(2):
                s.pending_path(i).write_bytes(b'video')
                s.accept(i, {'valid': True})
            s.finish('complete')
            for c in ORDER:
                self.assertEqual(len(list((s.path/c).glob('*.mp4'))), 2)
            with self.assertRaises(FileExistsError):
                Session(root, '被験者01', 2, 'ja', {})

    def test_names_and_translations(self):
        for name in ('../x', 'a/b', 'CON', 'nul.txt', 'x.', 'x ', '  ', 'COM1'):
            self.assertFalse(valid_name(name), name)
        self.assertTrue(valid_name('参加者_张三'))
        self.assertEqual(TEXT['zh'].keys(), TEXT['ja'].keys())
        self.assertEqual(TEXT['zh'].keys(), TEXT['en'].keys())
        for lang in ('zh', 'ja', 'en'):
            self.assertEqual(set(NAMES[lang]), set(ORDER))
            self.assertEqual(set(DESCRIPTIONS[lang]), set(ORDER))

    def test_timestamp_video_10_seconds_no_prepost_frames(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'video.mp4'
            w = TimestampedVideoWriter(path, 320, 180, 30, 100)
            frame = np.zeros((180, 320, 3), dtype=np.uint8)
            w.write_frame(frame, 99)  # pre-cue frames must not be included
            for i in range(300):
                w.write_frame(frame, 100 + i/30)
            self.assertEqual(w.finish(110), 10000)
            with av.open(str(path)) as container:
                frames = list(container.decode(video=0))
                self.assertEqual(len(frames), 300)
                self.assertAlmostEqual(float(container.streams.video[0].duration * container.streams.video[0].time_base), 10, places=3)
                self.assertEqual(frames[0].pts, 0)
                self.assertLess(float(frames[-1].pts * frames[-1].time_base), 10)

    def test_camera_accepts_low_resolution_and_low_fps(self):
        c = Camera(SimpleNamespace(), None)
        c.isRunning = lambda: True
        c.width, c.height = 640, 480
        c.latest = np.zeros((480, 640, 3), dtype=np.uint8)
        now = time.monotonic()
        c.latest_at = now
        c.times.append(now)
        self.assertTrue(c.stats()['ready'])
        c.width = 1280
        self.assertTrue(c.stats()['ready'])
        c.width = 1920
        c.times.clear()
        c.times.extend(now-4+i/10 for i in range(41))
        self.assertTrue(c.stats()['ready'])
        c.latest_at = now-3
        self.assertFalse(c.stats()['ready'])

    def test_end_boundary_rounding_does_not_extend_mp4(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'rounding.mp4'
            w = TimestampedVideoWriter(path, 320, 180, 30, 100)
            frame = np.zeros((180, 320, 3), dtype=np.uint8)
            for i in range(300):
                w.write_frame(frame, 100+i/30)
            w.write_frame(frame, 109.9996)
            w.finish(110)
            with av.open(str(path)) as container:
                stream = container.streams.video[0]
                self.assertEqual(float(stream.duration * stream.time_base), 10)

    def test_low_fps_clip_is_accepted(self):
        with tempfile.TemporaryDirectory() as root:
            c = Camera(SimpleNamespace(), SimpleNamespace(play=lambda: None))
            c.writer = TimestampedVideoWriter(Path(root)/'low.mp4', 320, 180, 30, 100)
            frame = np.zeros((180, 320, 3), dtype=np.uint8)
            c.clip_times = [100+i/10 for i in range(100)]
            for t in c.clip_times:
                c.writer.write_frame(frame, t)
            c.deadline = 110
            reports = []
            c.completed.connect(reports.append)
            c._finish()
            self.assertEqual(len(reports), 1)
            self.assertTrue(reports[0]['valid'])
            self.assertEqual(reports[0]['measured_fps'], 10)

if __name__ == '__main__':
    unittest.main()
