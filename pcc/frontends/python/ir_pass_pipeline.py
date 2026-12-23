"""Explicit owned IR optimization entrypoint for host tools.

Unsupported passes fail at selection; no external parser, optimizer or compiler
is loaded to fill a capability gap.
"""
from __future__ import annotations

import os
import sys

from pcc.frontends.python.compiled_owned_passes import run_module_passes
from pcc.frontends.python.pipeline_pass_config import OWNED_PASS_NAMES, owns_passes


class PythonIRPassError(RuntimeError):
    pass


def resolve_python_ir_pass_transport(raw=None):
    value = os.environ.get("PCC_PYTHON_IR_PASS_TRANSPORT", "") if raw is None else raw
    value = str(value or "").strip().lower()
    if value in ("", "text"):
        return "text"
    raise PythonIRPassError("PCC_PYTHON_IR_PASS_TRANSPORT=" + repr(value) + " was removed; owned passes consume pcc IR directly")


def _expand_pass_names(pass_names, ir_size=0, *, transport="text"):
    names = []
    for raw in pass_names:
        name = str(raw).strip()
        if name in ("default", "fast"):
            selected = ("mem2reg", "sroa")
        elif name in ("all", "full"):
            selected = OWNED_PASS_NAMES
        else:
            selected = (name,) if name else ()
        for selected_name in selected:
            if selected_name not in names:
                names.append(selected_name)
    return tuple(names)


def run_python_ir_pass_pipeline(ir_text, *, pass_names, module_name):
    resolve_python_ir_pass_transport()
    names = list(_expand_pass_names(pass_names))
    if not names:
        return str(ir_text)
    if not owns_passes(names):
        missing = [name for name in names if name not in OWNED_PASS_NAMES]
        raise PythonIRPassError("unsupported owned IR pass(es): " + ", ".join(missing))
    return run_module_passes(str(ir_text), names, module_name)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 3:
        print("usage: <module-name> <pass-csv> <ir-path>", file=sys.stderr)
        return 2
    module_name, pass_csv, path = argv
    with open(path, encoding="utf-8") as stream:
        text = stream.read()
    sys.stdout.write(run_python_ir_pass_pipeline(text, pass_names=pass_csv.split(","), module_name=module_name))
    return 0


# Register only this fully defined owner before from-imports capture its hooks.
# Optional diagnostics must not make an otherwise valid owner import fail.
try:
    from pcc.diagnostics.wiring import (
        _install_ir_pass_explain_and_tailcall as _pcc_install_diagnostics,
    )

    _pcc_install_diagnostics(sys.modules[__name__])
except Exception:
    pass


if __name__ == "__main__":
    raise SystemExit(main())
