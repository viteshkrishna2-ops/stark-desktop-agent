"""Local speech engines. No microphone access until explicitly requested."""
import os
import re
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
    root = Path(path)
    required = ("config.json", "model.bin", "tokenizer.json")
    if not all((root / name).is_file() for name in required):
        raise RuntimeError("Local Whisper model is incomplete; check config.json, model.bin and tokenizer.json.")
    from faster_whisper import WhisperModel
    return WhisperModel(path, device="cpu", compute_type="int8", local_files_only=True)


def configured_model():
    """Explicit model setting wins; discover only our dedicated local directory."""
    configured = os.environ.get("LOCAL_ASSISTANT_WHISPER_MODEL", "").strip()
    if configured:
        return configured
    local = os.environ.get("LOCALAPPDATA", "").strip()
    if local:
        candidate = Path(local) / "Stark" / "models" / "whisper-small"
        if all((candidate / name).is_file() for name in
               ("config.json", "model.bin", "tokenizer.json")):
            return str(candidate)
    return ""


def recognition_language():
    # Keep English commands stable for short utterances; allow multilingual auto-detect.
    value = os.environ.get("LOCAL_ASSISTANT_WHISPER_LANGUAGE", "en").strip().lower()
    if value == "auto":
        return None
    if not re.fullmatch(r"[a-z]{2,3}", value):
        raise RuntimeError("Invalid Whisper language. Use a language code such as en or te, or auto.")
    return value


def recognize_samples(model, samples, cancel, language):
    """Favor short-command accuracy and reject low-confidence partial results."""
    if cancel.is_set():
        return ""
    segments, _ = model.transcribe(
        samples, language=language, task="transcribe", beam_size=4,
        temperature=0.0, condition_on_previous_text=False, vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 350},
    )
    words = []
    for segment in segments:
        if cancel.is_set():
            return ""  # Never return a partially cancelled transcript.
        text = segment.text.strip()
        if not text:
            continue
        score = getattr(segment, "avg_logprob", None)
        silence = getattr(segment, "no_speech_prob", None)
        # A low-confidence recognized command must not silently become an action.
        if isinstance(score, (int, float)) and score < -0.9:
            raise RuntimeError("Speech was unclear; please try again. No task was run.")
        if isinstance(silence, (int, float)) and silence > 0.65:
            raise RuntimeError("Too little clear speech; please try again. No task was run.")
        words.append(text)
    return "" if cancel.is_set() else " ".join(words)


def transcribe(finish, cancel, seconds, on_decode=None):
    if cancel.is_set():
        return ""
    path = configured_model()
    if not path and os.name == "nt":
        return windows_speech(finish, cancel, seconds)
    if not os.path.isdir(path):
        raise RuntimeError("Select an existing local Whisper model directory.")
    language = recognition_language()
    import sounddevice as sd
    import numpy as np
    if finish.is_set() or cancel.is_set():
        return ""
    blocks = []
    gate = SpeechEnd()
    with sd.InputStream(samplerate=16000, channels=1, dtype="float32", blocksize=800) as stream:
        until = time.monotonic() + seconds
        while not cancel.is_set() and not finish.is_set() and time.monotonic() < until:
            data, overflow = stream.read(800)
            if overflow:
                raise RuntimeError("Audio dropped. Please repeat your task.")
            blocks.append(data.copy())
            if gate.feed(float(np.sqrt(np.mean(data ** 2)))):
                break
    if cancel.is_set() or not gate.started or len(blocks) < 5:
        return ""
    if not finish.is_set() and gate.quiet < 6:
        raise RuntimeError("Speech reached the time limit. Try a shorter task.")
    if on_decode is not None:
        on_decode()
    return recognize_samples(
        whisper_model(path), np.concatenate(blocks).reshape(-1), cancel, language
    )


class SpeechEnd:
    """50 ms blocks. Whisper VAD still validates speech before transcription."""
    def __init__(self):
        self.floor = .001
        self.active = self.quiet = 0
        self.started = False

    def feed(self, rms):
        if rms >= max(.003, self.floor * 3):
            self.active += 1
            self.started |= self.active >= 3
            self.quiet = 0
        else:
            if not self.started:
                self.floor = .9 * self.floor + .1 * rms
            self.active = 0
            self.quiet += 1
        return self.started and self.quiet >= 24
