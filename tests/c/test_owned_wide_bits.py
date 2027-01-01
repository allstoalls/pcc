"""The byte swap and the bit counts of 128-bit integers, from their 64-bit halves."""
import ctypes
import platform
import random
import sys

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.self_backend_wide_int import legalize_wide_integers
from tests.c.test_owned_wide_division import MASK, TARGETS

OPERATIONS = {
    "bswap": lambda value: int.from_bytes(value.to_bytes(16, "little"), "big"),
    "ctlz": lambda value: 128 - value.bit_length(),
    "cttz": lambda value: (value & -value).bit_length() - 1 if value else 128,
    "ctpop": int.bit_count,
}
UNAVAILABLE = None if sys.platform == "darwin" and platform.machine() == "arm64" else "requires the owned host loader on Darwin arm64"


def _module(target):
    lines = [f'target triple = "{target}"']
    for name in OPERATIONS:
        flag = ("i1 immarg", "i1 false") if name in ("ctlz", "cttz") else None
        lines += [f"declare i128 @llvm.{name}.i128(i128{', ' + flag[0] if flag else ''})",
                  f"define void @{name}(ptr %from, ptr %to) {{", "  %v = load i128, ptr %from, align 16",
                  f"  %r = call i128 @llvm.{name}.i128(i128 %v{', ' + flag[1] if flag else ''})",
                  "  store i128 %r, ptr %to, align 16", "  ret void", "}"]
    return "\n".join(lines) + "\n"


@pytest.mark.parametrize("target", TARGETS)
def test_each_operation_works_on_the_halves(target):
    ir = legalize_wide_integers(_module(target))
    assert all(f"@llvm.{name}.i128" not in ir and f"@llvm.{name}.i64" in ir for name in OPERATIONS)
    assert emit_owned_object(_module(target), target)


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_results_are_those_of_exact_integers():
    from pcc.backend.host_owned_load import load_functions

    memory, symbols = load_functions([("bits", _module("arm64-apple-darwin"))], "arm64-apple-darwin")
    rng = random.Random(3)
    values = [0, 1, 1 << 63, 1 << 64, 1 << 127, MASK, (1 << 64) - 1, MASK ^ (1 << 64) - 1]
    values += [rng.getrandbits(rng.randrange(1, 129)) << rng.randrange(0, 40) & MASK for _ in range(300)]
    block = (ctypes.c_uint64 * 6)()
    start = ctypes.addressof(block) + 15 & -16
    for name, wanted in OPERATIONS.items():
        function = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)(symbols["_" + name])
        for value in values:
            ctypes.memmove(start, value.to_bytes(16, "little"), 16)
            function(start, start + 16)
            assert int.from_bytes(ctypes.string_at(start + 16, 16), "little") == wanted(value), (name, hex(value))
    memory.close()
