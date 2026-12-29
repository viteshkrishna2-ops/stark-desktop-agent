"""Local service checks. No downloads, redirects, proxies or model execution."""
import http.client
import json
import os
from pathlib import Path
import subprocess

from local_assistant import AssistantError, validate_local_endpoint


def check_model(url, model):
    host, port = validate_local_endpoint(url)
    conn = http.client.HTTPConnection(host, port, timeout=3)
    try:
        conn.request("GET", "/api/tags")
        response = conn.getresponse()
        if response.status != 200:
            raise AssistantError(f"Cannot list local models (HTTP {response.status}).")
        body = response.read(1024*1024+1)
        if len(body) > 1024*1024:
            raise AssistantError("Unexpected local model list.")
        for item in json.loads(body)["models"]:
            if item.get("name") not in (model, model + ":latest"):
                continue
            if item.get("remote_model") or item.get("remote_host") or "cloud" in model.lower():
                raise AssistantError("Remote models are disabled.")
            if "capabilities" in item and "vision" not in item["capabilities"]:
                raise AssistantError("Select an installed vision model.")
            return item.get("size")
        raise AssistantError("Local model missing. Install a vision model in Ollama first.")
    finally:
        conn.close()


def start_server():
    root = Path(os.environ["LOCALAPPDATA"])
    choices = [root/"Programs/Ollama/ollama.exe", root/"FreeDesktopAgent/ollama/ollama.exe"]
    exe = next((p for p in choices if p.is_file()), None)
    if exe is None:
        raise AssistantError("Start your local Ollama server manually.")
    env = dict(os.environ, OLLAMA_HOST="127.0.0.1:11434", OLLAMA_NO_CLOUD="1")
    subprocess.Popen([str(exe),"serve"],env=env,creationflags=subprocess.CREATE_NO_WINDOW,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
