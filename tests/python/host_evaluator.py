"""pcc's evaluator, parser of ``ast`` nodes and tokenizer, run by CPython.

They are ordinary Python, so most of their tests need no build. The host has a
``_tokenize`` of its own, which only the import of the parser must not see.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

STDLIB = Path(__file__).resolve().parents[2] / "pcc" / "stdlib"


def load(name, modules=None):
    """Run ``pcc/stdlib/<name>.py`` with ``modules`` in place of CPython's."""
    spec = importlib.util.spec_from_file_location(name, STDLIB / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    saved = {other: sys.modules.get(other) for other in modules or {}}
    sys.modules.update(modules or {})
    try:
        spec.loader.exec_module(module)
    finally:
        for other, value in saved.items():
            if value is None:
                sys.modules.pop(other, None)
            else:
                sys.modules[other] = value
    return module


tokenizer = load("_tokenize")
# CPython has no modules of these names.
for _name in ("_ast_errors", "_ast_parser", "_pcc_annotation_text", "_pcc_incomplete", "_pcc_symbols",
              "_pcc_compile", "_pcc_frames", "_pcc_eval"):
    if _name not in sys.modules:
        sys.modules[_name] = load(_name, {"_tokenize": tokenizer})
parser = sys.modules["_ast_parser"]
evaluator = sys.modules["_pcc_eval"]
frames = sys.modules["_pcc_frames"]
run_compile = evaluator.run_compile
run_eval = evaluator.run_eval
run_exec = evaluator.run_exec
