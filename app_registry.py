"""Trusted desktop definitions. Never build these from model or page data."""
from dataclasses import dataclass
from types import MappingProxyType
import re
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path

WINDOW = ("launch", "focus", "maximize", "minimize", "restore")


@dataclass(frozen=True)
class App:
    launcher: str
    strategy: str
    actions: tuple = WINDOW
    package: str = ""
    image: str = ""
    window_class: str = ""
    voice_auto: bool = False
    aliases: tuple = ()
    reviewed: tuple = ()


APPS = MappingProxyType({
    "notepad": App("notepad.exe", "document", WINDOW + ("write blank",),
                   "Microsoft.WindowsNotepad_", "Notepad.exe", voice_auto=True, reviewed=("append copy",)),
    "calculator": App("calc.exe", "calculator", WINDOW + ("calculate",),
                      "Microsoft.WindowsCalculator_", "CalculatorApp.exe", voice_auto=True),
    "character map": App("charmap.exe", "child", window_class="#32770", voice_auto=True),
    "paint": App("PaintApp/mspaint.exe", "child", package="Microsoft.Paint_8wekyb3d8bbwe",
                 window_class="MSPaintApp", aliases=("microsoft paint", "ms paint", "m s paint")),
})
CHILDREN = "|".join(re.escape(k) for k,v in APPS.items() if v.strategy == "child")


def package_path(family):
    kernel=c.WinDLL("kernel32")
    names=kernel.GetPackagesByPackageFamily
    count,size=w.UINT(),w.UINT()
    rc=names(family,c.byref(count),None,c.byref(size),None)
    if rc!=122 or not 0<count.value<=64 or not 0<size.value<65536:
        raise RuntimeError("Package not available")
    buf=c.create_unicode_buffer(size.value)
    values=(w.LPWSTR*count.value)()
    if names(family,c.byref(count),values,c.byref(size),buf):
        raise RuntimeError("Package changed")
    for name in values:
        if name and name.startswith(family.split("_")[0]+"_") and name.endswith("__8wekyb3d8bbwe"):
            capacity=w.UINT(32768)
            location=c.create_unicode_buffer(capacity.value)
            if not kernel.GetPackagePathByFullName(name,c.byref(capacity),location):
                root = Path(location.value)
                if root.parts[1:3] == ("Program Files","WindowsApps") and len(root.parts)==4 and root.name==name:
                    yield root


def launcher(spec, system):
    if spec.strategy == "child" and spec.package:
        roots = list(package_path(spec.package))
        if len(roots)!=1 or roots[0].drive.lower()!=system.drive.lower():
            raise RuntimeError("No unique registered package")
        system = roots[0]
    return system / spec.launcher
