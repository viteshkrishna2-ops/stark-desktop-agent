"""Local speech engines. No microphone access until explicitly requested."""
import os
from pathlib import Path
import subprocess
import time
from functools import lru_cache


def windows_speech(finish, cancel, seconds, *options):
    exe = Path(__file__).with_name("StarkSpeech.exe")
    with subprocess.Popen(
        [str(exe), *options],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as process:
        try:
            if not options:
                deadline = time.monotonic() + seconds
                while process.poll() is None and time.monotonic() < deadline:
                    if finish.wait(.05) or cancel.is_set():
                        break
            if cancel.is_set():
                return ""
            output, _ = process.communicate(b"stop\n", timeout=12)
            if process.returncode:
                raise RuntimeError("Check Windows desktop speech, language pack and microphone access.")
            return " ".join(output.decode("utf8").splitlines()).strip()
        finally:
            if process.poll() is None:
                process.kill()


@lru_cache(maxsize=1)
def whisper_model(path):
    from faster_whisper import WhisperModel
    return WhisperModel(path, device="cpu", compute_type="int8", local_files_only=True)


def transcribe(finish, cancel, seconds):
    path = os.environ.get("LOCAL_ASSISTANT_WHISPER_MODEL", "").strip()
    if not path and os.name == "nt":
        return windows_speech(finish, cancel, seconds)
    if not os.path.isdir(path):
        raise RuntimeError("Select an existing local Whisper model directory.")
    import sounddevice as sd
    import numpy as np
    audio = sd.rec(seconds * 16000, samplerate=16000, channels=1, dtype="float32")
    started = time.monotonic()
    try:
        while time.monotonic() - started < seconds:
            if finish.wait(.05) or cancel.is_set():
                break
    finally:
        sd.stop()
    if cancel.is_set():
        return ""
    samples = int((time.monotonic() - started) * 16000)
    segments, _ = whisper_model(path).transcribe(np.asarray(audio[:samples]).reshape(-1), beam_size=1)
    return " ".join(segment.text.strip() for segment in segments if not cancel.is_set()).strip()
