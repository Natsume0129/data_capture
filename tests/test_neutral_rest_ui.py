from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def neutral_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from PySide6.QtCore import QObject, QSettings, Signal

    from capture_app import ui
    from capture_app.models import (
        ExperimentSettings,
        SamplingPlan,
        Scene,
        Segment,
        TTSSettings,
    )

    def unexpected_side_effect(*_args, **_kwargs) -> None:
        pytest.fail("Neutral-rest UI tests must not use real camera, TTS, or FFmpeg")

    class FakeCamera(QObject):
        error = Signal(str)

        def __init__(self, parent=None):
            super().__init__(parent)
            self.is_active = False
            self.is_recording = False
            self.duration_ms = 10_000
            self.started_paths: list[Path] = []
            self.stopped_paths: list[Path] = []
            self.current_path: Path | None = None

        @staticmethod
        def devices():
            return []

        def open(self, *_args, **_kwargs) -> None:
            unexpected_side_effect()

        def set_preview(self, _preview) -> None:
            pass

        def start_recording(self, requested_path: Path) -> Path:
            assert not self.is_recording
            path = Path(requested_path)
            assert path.is_relative_to(tmp_path)
            path.write_bytes(b"fake recording; not a playable video")
            self.started_paths.append(path)
            self.current_path = path
            self.is_recording = True
            return path

        def timestamp_ms(self) -> int:
            return self.duration_ms

        def stop_recording(self) -> tuple[Path, int]:
            assert self.is_recording and self.current_path is not None
            path = self.current_path
            self.stopped_paths.append(path)
            self.current_path = None
            self.is_recording = False
            return path, self.duration_ms

        def close(self) -> None:
            self.is_active = False
            self.is_recording = False
            self.current_path = None

    class FakeSplitManager:
        def __init__(self, *_args):
            self.queued = []
            self.shutdown_calls: list[bool] = []

        def enqueue(self, task) -> None:
            self.queued.append(task)

        def shutdown(self, wait: bool = False) -> None:
            self.shutdown_calls.append(wait)

    settings_file = tmp_path / "settings.ini"
    monkeypatch.setattr(
        ui,
        "QSettings",
        lambda *_args: QSettings(str(settings_file), QSettings.Format.IniFormat),
    )
    monkeypatch.setattr(ui, "CameraController", FakeCamera)
    monkeypatch.setattr(ui, "SplitManager", FakeSplitManager)
    monkeypatch.setattr(
        ui,
        "LocalWavPlayer",
        lambda: SimpleNamespace(stop=lambda: None, play=unexpected_side_effect),
    )
    monkeypatch.setattr(ui, "ensure_ffmpeg", unexpected_side_effect)
    monkeypatch.setattr(ui, "TTSGenerationThread", unexpected_side_effect)
    critical_errors: list[str] = []
    monkeypatch.setattr(
        ui.QMessageBox,
        "critical",
        lambda _parent, _title, message: critical_errors.append(str(message)),
    )
    monkeypatch.setattr(ui.QMessageBox, "information", unexpected_side_effect)

    def scene(scene_id: str, ordinal: int) -> Scene:
        return Scene(
            "test-set",
            "Test set",
            scene_id,
            ordinal,
            f"Scene {scene_id}",
            (Segment("test-set", scene_id, "S001", 1, "Stimulus", "smile", scene_dialogue=True),),
        )

    scenes = (scene("formal-1", 1), scene("formal-2", 2))
    practice_scene = scene("practice", 0)
    settings = ExperimentSettings(
        participant_id="neutral-ui-test",
        save_root=tmp_path / "data",
        target_segments=2,
        random_seed=42,
        split_mode="immediate",
        ffmpeg_path=tmp_path / "unused-ffmpeg.exe",
        ui_language="zh_CN",
        camera_device_id=b"",
        camera_description="",
        requested_width=1920,
        requested_height=1080,
        tts=TTSSettings(False, None, "cmn-CN", "", 1.0),
        practice_enabled=False,
        neutral_rest_seconds=10,
    )
    # An empty project root avoids loading unrelated real stimulus files.
    app, window = ui.create_application(tmp_path)
    harness = SimpleNamespace(
        app=app,
        window=window,
        camera=window.camera,
        scenes=scenes,
        settings=settings,
        settings_file=settings_file,
        critical_errors=critical_errors,
    )

    def begin(
        split_mode: str = "immediate", *, practice_enabled: bool = False
    ) -> None:
        harness.settings = replace(
            settings, split_mode=split_mode, practice_enabled=practice_enabled
        )
        window.settings = harness.settings
        count = sum(len(scene.segments) for scene in harness.scenes)
        window.plan = SamplingPlan(harness.scenes, count, count, 42, False)
        window.practice_scene = practice_scene if practice_enabled else None
        window._begin_session()
        assert not critical_errors
        assert window.session_paths is not None
        assert not window.isVisible()

    harness.begin = begin
    try:
        yield harness
    finally:
        window._cleanup_runtime(wait_for_splitter=True)
        window.stack.setCurrentWidget(window.setup)
        window.close()
        app.processEvents()


def _events(log_path: Path) -> list[dict]:
    return [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]


def _ready(window):
    if window.flow_state == "summary":
        window._advance()
    if window.flow_state == "dialogue_instruction":
        assert not window.camera.is_recording
        window._advance()
    assert window.flow_state == "response_ready"
    assert not window.camera.is_recording
    assert window.current_segment_start_ms is None
    assert window.experiment.advance_button.text() == window.translator.text("start_response")


@pytest.mark.parametrize("split_mode", ["immediate", "deferred"])
@pytest.mark.parametrize("format", ["scene_dialogue", "instruction_utterance"])
def test_space_bounds_each_recording_and_clip_without_neutral(neutral_session, split_mode, format):
    harness = neutral_session
    first = harness.scenes[0]
    segment = first.segments[0]
    if format == "instruction_utterance":
        segment = replace(segment, instruction="Instruction", utterance="Utterance", scene_dialogue=False)
    first = replace(first, segments=(segment, replace(segment, segment_id="S002", ordinal=2)))
    harness.scenes = (first, harness.scenes[1])
    harness.begin(split_mode)
    window, camera = harness.window, harness.camera
    paths = window.session_paths
    played = []
    window._play_text = played.append
    for index, duration in enumerate((4200, 6700)):
        played.clear()
        _ready(window)
        utterance = segment.utterance if segment.is_dialogue else segment.text
        assert utterance not in played
        assert len(camera.started_paths) == index
        camera.duration_ms = 90_000  # Waiting cannot become part of the next raw video.
        assert window.current_timings == []
        window.experiment.advance_shortcut.activated.emit()
        assert window.flow_state == "dialogue_utterance"
        assert camera.is_recording
        assert window.current_segment_start_ms == 0
        assert played[-1] == utterance
        assert window.experiment.advance_button.text() == window.translator.text("end_response")
        camera.duration_ms = duration
        window.experiment.advance_button.click()
        assert not camera.is_recording
        rows = window.manifest.rows()
        assert len(rows) == index + 1
        assert rows[index]["start_ms"] == 0
        assert rows[index]["end_ms"] == duration
        assert rows[index]["duration_ms"] == duration
    assert window.flow_state == "summary"
    assert window.current_scene is harness.scenes[1]
    assert window.captured_segments == 2
    assert window.neutral_clips == 0
    assert len(camera.started_paths) == len(camera.stopped_paths) == 2
    assert camera.started_paths[0] != camera.started_paths[1]
    assert all("neutral" not in path.name for path in camera.started_paths)
    tasks = window.split_manager.queued if split_mode == "immediate" else window.deferred_tasks
    assert [(task.start_ms, task.end_ms) for task in tasks] == [(0, 4200), (0, 6700)]
    assert [task.raw_path for task in tasks] == camera.started_paths
    events = _events(paths.logs / "events.jsonl")
    assert not any(event["event"].startswith("neutral_rest") for event in events)
    assert len([event for event in events if event["event"] == "recording_started"]) == 2
    session = json.loads(paths.session_json.read_text(encoding="utf-8"))
    assert session["neutral_rest"] == {
        "enabled": False, "duration_seconds": 0, "discard_start_ms": 0, "planned_clips": 0
    }
    _ready(window)
    window._advance()
    camera.duration_ms = 3100
    window._advance()
    assert window.finishing
    assert window.captured_segments == 3
    assert window.split_total == 3
    assert not camera.is_recording
    assert len(camera.started_paths) == 3
    assert not harness.critical_errors


def test_practice_uses_space_gating_and_skips_neutral(neutral_session):
    harness = neutral_session
    harness.begin(practice_enabled=True)
    window = harness.window
    window._advance()
    _ready(window)
    assert harness.camera.started_paths == []
    window._advance()
    harness.camera.duration_ms = 5000
    window._advance()
    assert window.flow_state == "summary"
    assert not window.is_practice
    assert window.current_scene is harness.scenes[0]
    assert window.manifest.rows() == []
    assert window.captured_segments == window.neutral_clips == window.split_total == 0
    assert len(harness.camera.started_paths) == 1
    assert harness.camera.started_paths[0].parent == window.session_paths.practice
    assert not harness.camera.is_recording


def test_old_neutral_setting_is_not_restored_or_exposed(neutral_session):
    harness = neutral_session
    window = harness.window
    window.qt_settings.setValue("neutral_rest_seconds", 17)
    window._restore_setup_settings()
    assert not hasattr(window.setup, "neutral_rest_spin")
    window._save_setup_settings(harness.settings)
    assert window.qt_settings.value("neutral_rest_seconds", type=int) == 0
    harness.begin()
    assert window.session_payload["neutral_rest"]["planned_clips"] == 0


@pytest.mark.parametrize("language", ["zh_CN", "en", "ja"])
def test_waiting_and_recording_labels_survive_language_refresh(neutral_session, language):
    harness = neutral_session
    harness.begin()
    window = harness.window
    window.translator.set_language(language)
    _ready(window)
    window.experiment.retranslate()
    assert window.experiment.recording_label.text() == window.translator.text("not_recording")
    assert window.experiment.recovery_hint.text() == window.translator.text("response_ready_hint")
    window._advance()
    window.experiment.retranslate()
    assert window.experiment.recording_label.text() == window.translator.text("recording_response")
    assert window.experiment.advance_button.text() == window.translator.text("end_response")
    harness.camera.duration_ms = 5000
    window._advance()


def test_abort_while_waiting_never_creates_recording(neutral_session):
    harness = neutral_session
    harness.begin()
    window = harness.window
    _ready(window)
    window._abort_session(require_confirmation=False)
    assert harness.camera.started_paths == []
    assert not harness.camera.is_recording
    assert window.flow_state == "idle"


def test_immediate_stop_waits_for_a_positive_clip(neutral_session, monkeypatch):
    from capture_app import ui

    warnings = []
    monkeypatch.setattr(ui.QMessageBox, "warning", lambda *args: warnings.append(args))
    harness = neutral_session
    harness.begin()
    window = harness.window
    _ready(window)
    window._advance()
    harness.camera.duration_ms = 0
    window._advance()
    assert warnings
    assert harness.camera.is_recording
    assert window.current_timings == []
    assert window.manifest.rows() == []
    harness.camera.duration_ms = 1200
    window._advance()
    assert not harness.camera.is_recording
    assert window.manifest.rows()[0]["duration_ms"] == 1200
