# Facial Expression Capture

Double-click `start_en.cmd` to launch in English. You can also select English in the setup screen. The recording workflow is identical to the Chinese and Japanese versions.

1. Enter a participant name or ID, choose the output folder, and set N (1–75; default 75).
2. Start the camera and check the preview. There is no minimum resolution or frame rate requirement.
3. Test the beep, confirm you heard it, and start the experiment.
4. Read the instructions, then press Space to display the scenario for this trial.
5. Read and imagine the scenario. When ready, press Space. After a two-second preparation period, the first beep signals you to make your expression.
6. When finished, press Space to stop recording early. Otherwise, recording stops automatically after 10 seconds. The second beep signals the end of recording.
7. Rest as needed, then press Space to continue. The first N of the 75 scenarios are presented in order, without repetition.

Keep looking at the center cross while recording and keep your body and head steady. Escape requests exit; completed recordings are retained.

Videos are saved in `data/participant_ID/expression`, numbered `expression_001.mp4` onward. The output folder can be changed in setup. Existing participant folders are not overwritten. `session.json` records the displayed prompt in English, its ID, recording measurements, actual duration, and stop reason (`space` or `timeout`). Incomplete recordings remain in `_incomplete`.

Videos use the camera's actual resolution and timestamps. No microphone audio is recorded. The maximum clip duration is 10 seconds; early stops preserve the actual duration. Beeps are subject to operating-system and audio-device latency.

The launcher uses the local `.venv` if present, otherwise the reference project's existing Python environment. For a standalone installation:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py --lang en
```
