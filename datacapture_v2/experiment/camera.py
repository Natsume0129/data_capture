"""DirectShow capture and timestamped clips, adapted from data_capture."""
import math
import struct
import threading
import wave
from collections import deque
from io import BytesIO
from time import monotonic

import cv2
from cv2_enumerate_cameras import enumerate_cameras
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage
from .video_recorder import TimestampedVideoWriter
from .content import DURATION

def tone_data():
    buffer = BytesIO()
    with wave.open(buffer, 'wb') as wav:
        wav.setparams((1, 2, 44100, 0, 'NONE', 'not compressed'))
        wav.writeframes(b''.join(struct.pack('<h', int(12000 * math.sin(2 * math.pi * 880 * i / 44100)
                         * min(1, i / 220, (6615-i) / 220))) for i in range(6615)))
    return buffer.getvalue()

class Tone:
    def __init__(self, path):
        self.path = str(path)
        path.write_bytes(tone_data())

    def play(self):
        import winsound
        winsound.PlaySound(self.path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)

def devices():
    return list(enumerate_cameras(cv2.CAP_DSHOW))

class Camera(QThread):
    preview = Signal(QImage)
    failed = Signal(str)
    completed = Signal(dict)

    def __init__(self, device, tone):
        super().__init__()
        self.device, self.tone = device, tone
        self.lock = threading.RLock()
        self.times = deque(maxlen=150)
        self.writer = None
        self.timer = None
        self.latest = None
        self.latest_at = 0
        self.width = self.height = 0
        self.show_preview = True
        self.clip_times = []
        self.info = {}

    def stats(self):
        with self.lock:
            times = list(self.times)
            span = times[-1] - times[0] if len(times) > 1 else 0
            fps = (len(times) - 1) / span if span else 0
            fresh = monotonic() - self.latest_at < 2.0
            gap = max((b-a for a, b in zip(times, times[1:])), default=0)
            return dict(self.info, width=self.width, height=self.height, measured_fps=fps,
                        window_seconds=span, fresh=fresh, max_gap_seconds=gap,
                        ready=self.isRunning() and fresh and self.latest is not None and
                              self.width > 0 and self.height > 0)

    def run(self):
        cap = None
        try:
            # Prefer HD when supported, but retry an untouched driver default.
            for mjpeg in (True, False):
                cap = cv2.VideoCapture(int(self.device.index), int(self.device.backend))
                if not cap.isOpened():
                    raise RuntimeError('Cannot open camera / カメラを開けません / 无法打开摄像头')
                if mjpeg:
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
                    cap.set(cv2.CAP_PROP_FPS, 30)
                    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
                ok, frame = cap.read()
                if ok and frame is not None:
                    break
                cap.release()
            if not ok or frame is None:
                raise RuntimeError('No camera frames / カメラ映像なし / 摄像头无画面')
            self.height, self.width = frame.shape[:2]
            self.info = dict(device=str(self.device.name), reported_fps=cap.get(cv2.CAP_PROP_FPS),
                             fourcc=int(cap.get(cv2.CAP_PROP_FOURCC)).to_bytes(4, 'little').decode('ascii', 'replace'))
            preview_at = 0
            while not self.isInterruptionRequested():
                now = monotonic()
                with self.lock:
                    self.latest, self.latest_at = frame, now
                    self.times.append(now)
                    if self.writer and round((now - self.writer.started_at) * 1000) < round(DURATION * 1000):
                        before = self.writer.frame_count
                        self.writer.write_frame(frame, now)
                        if self.writer.frame_count > before:
                            self.clip_times.append(now)
                if self.show_preview and now - preview_at >= 0.08:
                    rgb = cv2.cvtColor(cv2.resize(frame, (768, 432)), cv2.COLOR_BGR2RGB)
                    self.preview.emit(QImage(rgb.data, 768, 432, rgb.strides[0], QImage.Format.Format_RGB888).copy())
                    preview_at = now
                ok, frame = cap.read()
                if not ok or frame is None:
                    raise RuntimeError('Camera disconnected / カメラ切断 / 摄像头连接中断')
                if frame.shape[:2] != (self.height, self.width):
                    raise RuntimeError('Camera resolution changed during capture')
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            self.abort()
            if cap is not None:
                cap.release()

    def record(self, path):
        with self.lock:
            if self.writer or not self.stats()['ready']:
                raise RuntimeError('Camera not ready / カメラ準備未完了 / 摄像头尚无有效画面')
            writer = TimestampedVideoWriter(path, self.width, self.height, 30, monotonic())
            try:
                # Initialize encoder before the cue. The initial image is at most one frame old.
                writer.write_frame(self.latest, self.latest_at, initial=True)
                start = monotonic()
                writer.started_at = start
                self.tone.play()
                self.deadline = start + DURATION
                self.clip_times = []
                self.writer = writer
                self.timer = threading.Timer(max(0, self.deadline - monotonic()), self._finish, args=(writer,))
                self.timer.daemon = True
                self.timer.start()
            except Exception:
                writer.abort()
                self.writer = None
                raise

    def finish_early(self):
        self._finish(early=True)

    def _finish(self, expected_writer=None, *, early=False):
        try:
            with self.lock:
                if not self.writer:
                    return
                if expected_writer is not None and self.writer is not expected_writer:
                    return
                writer, self.writer = self.writer, None
                if self.timer:
                    self.timer.cancel()
                cue_at = monotonic()
                stopped_at = min(self.deadline, max(writer.started_at + .001, cue_at)) if early else self.deadline
                self.tone.play()
                duration = writer.finish(stopped_at)
                times = [writer.started_at, *self.clip_times, stopped_at]
                fps = len(self.clip_times) / (stopped_at - writer.started_at)
                gap = max(b-a for a, b in zip(times, times[1:]))
                self.completed.emit(dict(duration_ms=duration, frames=writer.frame_count,
                                         measured_fps=fps, max_gap_seconds=gap,
                                         end_reason='space' if early and stopped_at < self.deadline else 'timeout',
                                         end_cue_delay_ms=round((cue_at-stopped_at)*1000, 2),
                                         valid=True))
        except Exception as exc:
            self.failed.emit(str(exc))

    def abort(self):
        with self.lock:
            if self.timer:
                self.timer.cancel()
            if self.writer:
                writer, self.writer = self.writer, None
                writer.abort()

    def stop(self):
        self.requestInterruption()
        self.abort()
        # Keep ownership of the QThread if a driver blocks; never destroy a running thread.
        return self.wait(3000)
