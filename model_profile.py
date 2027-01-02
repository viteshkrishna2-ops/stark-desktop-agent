"""Fixed local Ollama profiles. The current process never switches mid-task."""
import os
from pathlib import Path
import tempfile

QWEN = "qwen2.5vl:3b"
BONSAI = "bonsai-2:9b"
NAMES = {QWEN: "Qwen", BONSAI: "Bonsai"}


def preference():
    folder = os.environ.get("LOCALAPPDATA")
    return Path(folder) / "Stark" / "model.txt" if folder else None


def selected():
    path = preference()
    if path:
        try:
            with path.open("rb") as source:
                if source.read(64) == (BONSAI + "\n").encode():
                    return BONSAI
        except OSError:
            pass
    return QWEN


def save(model):
    if model not in NAMES:
        raise ValueError("Unknown local model.")
    path = preference()
    if not path:
        raise OSError("No local settings folder.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        out.write((model + "\n").encode())
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


MODEL = selected()


def chat(payload):
    if payload["model"] != BONSAI:
        return payload
    # Respect compact chat contexts and use 4K for structured or image prompts.
    options = {"num_ctx": 4096 if payload.get("messages") else 2048, **payload.get("options", {})}
    return {**payload, "think": False, "options": options}
