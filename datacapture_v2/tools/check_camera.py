"""Read-only live camera measurement; no video is saved."""
import json
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QCoreApplication
from experiment.camera import Camera, devices

app = QCoreApplication([])
found = devices()
print(json.dumps({'devices': [str(d.name) for d in found]}, ensure_ascii=False), flush=True)
for device in found:
    camera = Camera(device, None)
    camera.show_preview = False
    camera.failed.connect(lambda text: print(text, flush=True))
    camera.start()
    deadline = time.monotonic()+12
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.1)
        if camera.stats()['window_seconds'] >= 4:
            break
    print(json.dumps(camera.stats(), ensure_ascii=False), flush=True)
    if not camera.stop():
        print('Camera driver did not stop; waiting for release.', flush=True)
        camera.wait()
