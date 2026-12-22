"""Standalone native optimizer entry: PASS_CSV INPUT.ll OUTPUT.ll.

This is an explicit, growing set of owned scalar/CFG passes, not a claim of
full LLVM O2 parity. The same entry is runnable by host Python or compiled pcc.
"""

import sys
import os

from pcc.extern import c_int64, extern

from pcc.frontends.python.compiled_owned_passes import run_owned_passes


_heap_live_bytes = extern("pcc_os_heap_in_use_bytes", (), c_int64)
_heap_capacity_bytes = extern("pcc_os_heap_capacity_bytes", (), c_int64)


def _print_step(event) -> None:
    name = event["pass"]
    sys.stderr.write(name + " changed=" + str(event["changed"]) + " seconds=" + str(event["seconds"]) + "\n")
    if os.environ.get("PCC_OPT_PROFILE_MEMORY", "") == "1":
        live = _heap_live_bytes()
        capacity = _heap_capacity_bytes()
        sys.stderr.write(name + " heap_live=" + str(live) + " heap_capacity=" + str(capacity) + "\n")


def optimize_ir(text: str, passes: str) -> str:
    return run_owned_passes(text, passes.split(","), observe=_print_step)


def main() -> None:
    if len(sys.argv) != 4:
        raise ValueError("expected PASS_CSV INPUT.ll OUTPUT.ll")
    with open(sys.argv[2], "r") as stream:
        text = stream.read()
    text = optimize_ir(text, sys.argv[1])
    with open(sys.argv[3], "w") as stream:
        stream.write(text)


if __name__ == "__main__":
    main()
