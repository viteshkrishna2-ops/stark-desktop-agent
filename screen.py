"""Transient primary-display captures. No frame or OCR data is written to disk."""
from dataclasses import dataclass
from io import BytesIO
import ctypes
from ctypes import wintypes

from local_assistant import AssistantError, validate_action


def clip(rect, size):
    x, y, r, b = rect
    x, y, r, b = max(x, 0), max(y, 0), min(size[0], r), min(size[1], b)
    if x >= r or y >= b:
        raise AssistantError("Move the target onto the primary display and retry.")
    return x, y, r, b


def window_info(api, hwnd, size):
    rect = wintypes.RECT()
    pid = wintypes.DWORD()
    handle = wintypes.HWND(hwnd)
    if not api.GetWindowRect(handle, ctypes.byref(rect)) or not api.GetWindowThreadProcessId(
        handle, ctypes.byref(pid)
    ):
        raise AssistantError("Window no longer available.")
    return pid.value, clip((rect.left, rect.top, rect.right, rect.bottom), size)


def check_pointer(api, hwnd, action):
    api.WindowFromPoint.restype = api.GetAncestor.restype = wintypes.HWND
    for prefix in ("", "start_", "end_"):
        if prefix + "x" in action:
            point = wintypes.POINT(action[prefix+"x"], action[prefix+"y"])
            hit = api.WindowFromPoint(point)
            if not hit or api.GetAncestor(wintypes.HWND(hit), 2) != hwnd:
                raise AssistantError("Pointer target is outside the approved window.")


@dataclass(frozen=True)
class Frame:
    display: tuple
    bounds: tuple
    model_size: tuple
    identity: tuple
    signature: bytes

    def project(self, action):
        result = validate_action(action, *self.model_size)
        for prefix in ("", "start_", "end_"):
            for axis, key in enumerate(("x", "y")):
                field = prefix + key
                if field in result:
                    extent = self.bounds[axis+2] - self.bounds[axis]
                    result[field] = self.bounds[axis] + result[field] * extent // self.model_size[axis]
        return validate_action(result, *self.display)

    def verify(self, image, identity):
        if image.size != self.display or self.identity != identity:
            raise AssistantError("Window or screen changed. Capture again.")
        signature = fingerprint(image, identity[1])
        # Allow a blinking caret and small rendering differences.
        changes = sum(abs(a-b) > 18 for a, b in zip(self.signature, signature))
        if changes > len(signature) * 0.003:
            raise AssistantError("Target content changed. Review a fresh capture.")


def fingerprint(image, rect):
    return image.crop(rect).resize((160, 100)).convert("L").tobytes()


def prepare(image, identity, crop=True):
    bounds = identity[1] if crop else (0, 0, *image.size)
    view = image.crop(bounds)
    view.thumbnail((896, 672))
    data = BytesIO()
    view.save(data, format="PNG", compress_level=2)
    return Frame(image.size, bounds, view.size, identity, fingerprint(image, identity[1])), data.getvalue()
