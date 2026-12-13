"""Record one real 10-second C920 diagnostic clip, outside participant data."""
import json
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import av
from PySide6.QtCore import QCoreApplication
from experiment.camera import Camera, Tone, devices

app = QCoreApplication([])
root = Path(__file__).resolve().parents[1]
out = root/'test-output'
out.mkdir(exist_ok=True)
device = next(d for d in devices() if 'c920' in str(d.name).lower())
camera = Camera(device, Tone(out/'test-cue.wav'))
camera.show_preview = False
result = {}
def complete(report):
    result.update(report)
def fail(error):
    result['error'] = error
camera.completed.connect(complete)
camera.failed.connect(fail)
camera.start()
try:
    deadline = time.monotonic()+20
    while not camera.stats()['ready'] and time.monotonic()<deadline and not result:
        app.processEvents()
        time.sleep(.05)
    result['camera'] = camera.stats()
    if not camera.stats()['ready']:
        raise RuntimeError('C920 did not meet capture requirements')
    path = out/'c920_10s.mp4'
    camera.record(path)
    deadline = time.monotonic()+15
    while 'duration_ms' not in result and 'error' not in result and time.monotonic()<deadline:
        app.processEvents()
        time.sleep(.01)
    if 'duration_ms' not in result:
        raise RuntimeError(str(result))
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        result['decoded'] = dict(width=stream.width, height=stream.height,
                                 duration_seconds=float(stream.duration*stream.time_base),
                                 frames=sum(1 for _ in container.decode(video=0)))
finally:
    if not camera.stop():
        camera.wait()
    (out/'c920-report.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
