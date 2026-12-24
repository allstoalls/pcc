#!/usr/bin/env python3
"""Type-check every module of the Stage1 source closure without building it.

pcc refuses a program with a type error, and it compiles itself. This checks
the compiler's own sources as Stage1 would: the production source graph, one
closed-world export context, then type inference per module. It reports all the
modules that fail instead of the first one, and generates no code.

Example:
    python scripts/check_compiler_types.py --jobs 8
"""
from __future__ import annotations

import argparse
import concurrent.futures
import multiprocessing
from pathlib import Path
import sys

_STATE = {}


def _check(index: int) -> tuple:
    from pcc.frontends.python.pipeline_context import _contextual_host_params_for_module
    from pcc.frontends.python.type_infer import infer_module

    name = _STATE["names"][index]
    exports = _STATE["exports"]
    others = {owner: table for owner, table in exports.items() if owner != name}
    module = _STATE["modules"][index]
    try:
        infer_module(
            module, external_exports=others, derived_class_map=_STATE["derived"],
            contextual_host_params=_contextual_host_params_for_module(module, name),
            own_exports=exports.get(name),
        )
    except Exception as error:
        return name, type(error).__name__ + ": " + str(error)
    return name, ""


def main(argv=None) -> int:
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    sys.path.insert(0, str(root / "scripts"))
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--entry", type=Path, default=root / "pcc" / "__main__.py")
    parser.add_argument("--jobs", type=int, default=6)
    args = parser.parse_args(argv)
    from probe_stage1_closure import _discover_stage1_closure

    from pcc.frontends.python.pipeline import build_closed_world_context

    sources, names, _options, _admissions = _discover_stage1_closure(str(args.entry))
    modules, exports, derived = build_closed_world_context(sources, names, None)
    _STATE.update(names=names, modules=modules, exports=exports, derived=derived)
    failed = 0
    with concurrent.futures.ProcessPoolExecutor(args.jobs, multiprocessing.get_context("fork")) as pool:
        for name, error in pool.map(_check, range(len(names)), chunksize=4):
            if error:
                failed += 1
                print(name + ": " + error)
    print(str(len(names)) + " modules checked, " + str(failed) + " failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
