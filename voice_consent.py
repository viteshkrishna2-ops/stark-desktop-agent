"""Optional per-user approval for an exact, answers-only voice configuration."""
import json
import os
from pathlib import Path
import tempfile

from voice_tasks import Scope


def location():
    base=os.environ.get("LOCALAPPDATA")
    if base and Path(base).is_absolute():
        return Path(base)/"Stark"/"voice-consent.json"


def local_only(scope):
    return not (scope.windows or scope.site or scope.shared)


def record(scope):
    if not local_only(scope):
        raise ValueError("App and tab approvals are never persistent.")
    return dict(version=1,local_voice=True,wake=scope.wake,chat=scope.chat,interrupt=scope.interrupt)


def load():
    path=location()
    if path is None:
        return
    try:
        with path.open("rb") as file:
            raw=file.read(1025)
            if len(raw)>1024:
                return
            data=json.loads(raw)
        if not isinstance(data,dict) or set(data)!=set(record(Scope())):
            return
        if type(data["version"]) is not int or data["version"]!=1 or data["local_voice"] is not True:
            return
        if all(type(data[k]) is bool for k in ("wake","chat","interrupt")):
            return Scope(wake=data["wake"],chat=data["chat"],interrupt=data["interrupt"])
    except (OSError,ValueError,RecursionError):
        return


def remember(scope):
    data=record(scope)
    path=location()
    if path is None:
        raise OSError("Local app data unavailable.")
    path.parent.mkdir(parents=True,exist_ok=True)
    f=tempfile.NamedTemporaryFile(dir=path.parent,delete=False)
    temp=Path(f.name)
    try:
        with f:
            f.write(json.dumps(data).encode("ascii"))
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def forget():
    path=location()
    if path is None:
        raise OSError("Local app data unavailable.")
    path.unlink(missing_ok=True)
