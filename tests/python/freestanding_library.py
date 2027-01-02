"""A freestanding module of the runtime as a library that ctypes loads."""
import ctypes
import platform
import subprocess
import sys
from pathlib import Path

import pytest

RUNTIME = Path(__file__).absolute().parents[2] / "pcc" / "runtime" / "py"
TARGET = "arm64-apple-darwin"
NATIVE = pytest.mark.pcc_gate(unavailable=None if sys.platform == "darwin" and platform.machine() == "arm64"
                              else "requires a native Darwin arm64 library")


def library(name, folder):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.python import pipeline

    text, program, path = folder / (name + ".ll"), folder / (name + ".o"), folder / (name + ".dylib")
    pipeline.compile_python(str(RUNTIME / (name + ".py")), str(text), emit_llvm_only=True, python_library=True,
                            target_triple=TARGET)
    program.write_bytes(emit_owned_object(text.read_text("utf-8"), TARGET))
    subprocess.run(["cc", "-dynamiclib", "-o", path, program], check=True)
    return ctypes.CDLL(str(path))


def word(loaded, name):
    """A function of the library whose whole-number arguments and result have 64 bits."""
    function = getattr(loaded, name)
    function.restype = ctypes.c_int64
    return lambda *arguments: function(*(ctypes.c_int64(item) if isinstance(item, int) else item for item in arguments))
