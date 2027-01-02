"""Local speech engines. No microphone access until explicitly requested."""
import os
import re
from pathlib import Path
import subprocess
import threading
import time
from concurrent.futures import Future
from functools import lru_cache
from microphone import AudioIssue, explain, input_stream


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
        raise AudioIssue("Local Whisper model is incomplete. Check config.json, model.bin and tokenizer.json.")
    from faster_whisper import WhisperModel
    # Short commands on the Windows reference machine were slower with more
    # threads. Keep the beam and segment confidence thresholds unchanged.
    threads=min(3,max(1,(os.cpu_count() or 2)-1))
    return WhisperModel(path, device="cpu", cpu_threads=threads, compute_type="int8", local_files_only=True)


_load_lock=threading.Lock()


def load_while_recording(path, cancel):
    """Overlap the first local model load with speech, never open an audio device here."""
    pending=Future()
    def load():
        try:
            # A cancelled recording may still have a model load in flight.
            with _load_lock:
                pending.set_result(None if cancel.is_set() else whisper_model(path))
        except Exception as exc:
            pending.set_exception(explain(exc,"load"))
    threading.Thread(target=load,daemon=True).start()
    return pending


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
    if value in ("en-in","en_in"):
        return "en"
    if not re.fullmatch(r"[a-z]{2,3}", value):
        raise AudioIssue("Invalid Whisper language. Use a language code such as en or te, or auto.")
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
            raise AudioIssue("Whisper confidence too low. Speak closer and repeat. No task was run.",retry=True)
        if isinstance(silence, (int, float)) and silence > 0.65:
            raise AudioIssue("Whisper detected mostly silence. Check the mic level. No task was run.",retry=True)
        words.append(text)
    return "" if cancel.is_set() else " ".join(words)


def wait_for(future,cancel):
    while not future.done():
        if cancel.wait(.025):
            return None
    return None if cancel.is_set() else future.result()


def preview_silence(model,samples,language,cancel):
    """Decode once during the quiet tail. The listener alone may accept it."""
    future=Future()
    def decode():
        try:
            future.set_result(recognize_samples(model,samples,cancel,language))
        except Exception as exc:
            future.set_exception(exc)
    threading.Thread(target=decode,daemon=True).start()
    return future


def transcribe(finish, cancel, seconds, on_decode=None, *, floor=None, quick=None, expected=None, dictation=False):
    if cancel.is_set():
        return ""
    path = configured_model()
    if quick and not path:
        raise AudioIssue("Local Whisper is required for voice sessions. Check the model folder.")
    if not path and os.name == "nt":
        return windows_speech(finish, cancel, seconds)
    if not os.path.isdir(path):
        raise AudioIssue("Select an existing local Whisper model directory.")
    language = recognition_language()
    import numpy as np
    if finish.is_set() or cancel.is_set():
        return ""
    blocks = []
    gate = SpeechEnd(floor, soft=bool(quick) or dictation)
    first=None
    short=None
    pending=None
    preview=None
    discard=threading.Event()
    ended=False
    peak=0
    with input_stream(cancel,expected=expected) as stream:
        until = time.monotonic() + seconds
        while not cancel.is_set() and not finish.is_set() and time.monotonic() < until:
            try:
                data,_=stream.read(800)
            except Exception:
                discard.set()
                if cancel.is_set():
                    return ""
                raise
            blocks.append(data.copy())
            rms=float(np.sqrt(np.mean(data ** 2)))
            peak=max(peak,rms)
            ended=gate.feed(rms)
            if gate.active==1 and first is None:
                first=len(blocks)-1
            if gate.started and pending is None and not cancel.is_set():
                pending=load_while_recording(path,cancel)
            # Keep the full 1.2s end-of-speech guard. Even one non-silent block
            # invalidates the prediction. Never use it for a manual early finish.
            quiet=rms<.0007 and gate.quiet>0
            # A calibrated noise floor may help with the limited reply
            # grammar only. Action transcripts still need the strict tail.
            room_quiet=quiet or (floor is not None and gate.quiet>0 and rms<=floor*1.35)
            if (preview is not None and not quiet) or (short is not None and not room_quiet):
                discard.set()
            if (quick and language=="en" and gate.started and room_quiet and gate.quiet==4
                    and short is None and len(blocks)-first<=49 and not cancel.is_set()):
                # Only the bounded conversational vocabulary can skip Whisper.
                # Trim leading wait and all but 100 ms of silence for the
                # full-utterance check. Never dispatch on partial silence.
                clip=np.concatenate(blocks[max(0,first-3):-2]).reshape(-1)
                short=quick(clip,discard)
            if (preview is None and gate.quiet==(8 if quick else 10) and gate.started and quiet
                    and not discard.is_set() and not (short and short.done() and short.result())
                    and pending is not None and pending.done() and not cancel.is_set()):
                tail=(SpeechEnd.END_BLOCKS-gate.quiet)*800
                samples=np.pad(np.concatenate(blocks).reshape(-1),(0,tail))
                preview=preview_silence(pending.result(),samples,language,discard)
            if ended:
                break
    if cancel.is_set() or not gate.started or len(blocks) < 5:
        discard.set()
        if (quick or dictation) and not cancel.is_set() and len(blocks)>20 and peak<.00001:
            raise AudioIssue("Microphone returned silence. Unmute it and check the Windows input level.")
        if (quick or dictation) and not cancel.is_set() and peak>=.0005:
            raise AudioIssue("No clear speech above room noise. Move closer or run Mic check.",retry=True)
        return ""
    if not finish.is_set() and gate.quiet < 6:
        discard.set()
        raise AudioIssue("No clear pause before the time limit. Run Mic check for room noise or try a shorter request.",retry=True)
    if on_decode is not None:
        on_decode()
    if short is not None and ended and not discard.is_set() and short.done() and short.result():
        discard.set()
        return "" if cancel.is_set() else short.result()
    if short is not None and not preview:
        discard.set()
    if preview is not None:
        if ended and not discard.is_set():
            try:
                return wait_for(preview,cancel) or ""
            finally:
                discard.set()
        discard.set()
    model=wait_for(pending,cancel)
    if model is None:
        return ""
    samples=np.concatenate(blocks).reshape(-1)
    if quick:
        # Stop must release the voice session even during a full re-decode.
        return wait_for(preview_silence(model,samples,language,cancel),cancel) or ""
    return recognize_samples(model,samples,cancel,language)


class SpeechEnd:
    """50 ms blocks. Whisper VAD still validates action transcripts."""
    END_BLOCKS=24
    def __init__(self, floor=None, *, soft=False):
        self.floor = .001 if floor is None else floor
        self.soft = soft
        self.calibrated = floor is not None
        self.active = self.quiet = 0
        self.started = False

    def feed(self, rms):
        # Only consider softer onsets after observing a quiet room. Keep the
        # existing endpoint, Whisper VAD and confidence checks for every turn.
        if rms >= max(.0007 if self.soft else .003, self.floor * 3):
            self.active += 1
            self.started |= self.active >= 3
            self.quiet = 0
        else:
            if not self.started and not self.calibrated:
                self.floor = .9 * self.floor + .1 * rms
            self.active = 0
            self.quiet += 1
        return self.started and self.quiet >= self.END_BLOCKS
