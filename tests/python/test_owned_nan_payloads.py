"""nan and nanf of the owned C library, C17 7.12.11.2: the string gives the payload."""
import ctypes
import platform
import struct
import sys
from pathlib import Path

import pytest

from pcc.frontends.python import owned_runtime_build as owned
from pcc.ir.optimization.driver import optimize_ir

RUNTIME = Path(__file__).resolve().parents[2] / "pcc/runtime"
TARGET, MODULE = "arm64-apple-darwin", "freestanding_c_math"
UNAVAILABLE = (None if sys.platform == "darwin" and platform.machine() == "arm64"
               else "owned in-process loader requires Darwin arm64")
TEXTS = ("", "0", "1", "3", "0x12", "0XaBc", "017", "018", "12x", "x", "0x", "0xg", " 1", "-1", "+1", "@", ":", "4194303",
         "4194304", "0xffffffff", "2251799813685247", "2251799813685248", "0xfffffffffffff")


@pytest.fixture(scope="module")
def functions(tmp_path_factory):
    from pcc.backend.host_owned_load import load_functions
    output = tmp_path_factory.mktemp("nan") / (MODULE + ".ll")
    owned._compile_runtime_module(MODULE, str(RUNTIME / "py" / (MODULE + ".py")), str(output), TARGET)
    errno = 'target triple = "' + TARGET + '"\n' + "define void @pcc_errno_set(i32 %value) {\n  ret void\n}\n"
    units = [("math", optimize_ir(output.read_text(), owned.runtime_ir_passes(str(RUNTIME)))), ("errno", errno)]
    memory, symbols = load_functions(units, TARGET)
    result = {name: ctypes.CFUNCTYPE(kind, ctypes.c_char_p)(symbols["_" + name])
              for name, kind in (("nan", ctypes.c_double), ("nanf", ctypes.c_float))}
    result["nan"].memory = memory
    return result


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("text", TEXTS)
def test_payload_is_that_of_the_system(functions, text):
    system = ctypes.CDLL(None)
    system.nan.restype, system.nan.argtypes = ctypes.c_double, (ctypes.c_char_p,)
    assert struct.pack("<d", functions["nan"](text.encode())) == struct.pack("<d", system.nan(text.encode()))


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("text,bits", (("", 0x7FC00000), ("3", 0x7FC00003), ("0x12", 0x7FC00012), ("4194303", 0x7FFFFFFF),
                                       ("0x400001", 0x7FC00001), ("abc", 0x7FC00000)))
def test_payload_of_a_float(functions, text, bits):
    # ctypes widens the result, which keeps the payload in the upper bits.
    value = functions["nanf"](text.encode())
    assert struct.unpack("<Q", struct.pack("<d", value))[0] == 0x7FF8000000000000 | (bits & 0x3FFFFF) << 29
