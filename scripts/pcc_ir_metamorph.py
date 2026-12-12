#!/usr/bin/env python3
"""Seeded semantics-preserving IR mutations: mutate, recovery and idempotence.

    pcc_ir_metamorph.py mutate IN.ll OUT.ll --seed N [--mutations a,b] [--rate R]
    pcc_ir_metamorph.py recover IN.ll [--passes CSV|runtime] [--seeds N]
    pcc_ir_metamorph.py idempotence IN.ll [--passes CSV|runtime]

``mutate`` writes one variant of IN.ll; compile and run it against the original
to test an optimizer or backend on the same meaning in a different shape.
``recover`` reports, per mutation and function, what the owned pass list does
not fold back (``optimize(mutate(x))`` against ``optimize(x)``, with local
names, phi order and literal spelling normalized). ``idempotence`` reports the
functions a pass list still changes when it runs on its own output. Both
reports exit 1 when they find something. ``--passes runtime`` selects the
runtime archive's list from ``pcc/runtime/Makefile``. The model lives in
``pcc/diagnostics/ir_metamorph.py``; the tests are
``tests/python/test_ir_metamorph.py``.
"""

from __future__ import annotations

import argparse
import collections
import difflib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pcc.diagnostics.ir_metamorph import (  # noqa: E402
    MUTATIONS,
    RECOVERABLE_MUTATIONS,
    mutate_ir,
    recovery_gaps,
    second_run_changes,
)


def _pass_names(raw: str) -> list[str]:
    if raw == "runtime":
        from pcc.frontends.python.owned_runtime_build import runtime_ir_passes

        raw = runtime_ir_passes(str(ROOT / "pcc" / "runtime"))
    names = [name.strip() for name in raw.split(",") if name.strip()]
    if not names:
        raise SystemExit("empty pass list")
    return names


def _optimizer(raw: str):
    from pcc.frontends.python.compiled_owned_passes import run_owned_passes

    names = _pass_names(raw)
    return lambda text: run_owned_passes(text, names)


def _diff(expected: str, actual: str, limit: int) -> list[str]:
    lines = [
        line for line in difflib.unified_diff(
            expected.splitlines(), actual.splitlines(), lineterm="", n=0)
        if line[:1] in "+-" and not line.startswith(("+++", "---"))
    ]
    return lines[:limit]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    mutate = commands.add_parser("mutate")
    mutate.add_argument("input")
    mutate.add_argument("output")
    mutate.add_argument("--seed", type=int, required=True)
    mutate.add_argument("--mutations", default=",".join(MUTATIONS))
    mutate.add_argument("--rate", type=float, default=0.5)
    recover = commands.add_parser("recover")
    recover.add_argument("input")
    recover.add_argument("--passes", default="runtime")
    recover.add_argument("--seeds", type=int, default=4)
    recover.add_argument("--mutations", default=",".join(RECOVERABLE_MUTATIONS))
    recover.add_argument("--diff-lines", type=int, default=12)
    idempotence = commands.add_parser("idempotence")
    idempotence.add_argument("input")
    idempotence.add_argument("--passes", default="runtime")
    idempotence.add_argument("--diff-lines", type=int, default=12)
    args = parser.parse_args(argv)

    text = Path(args.input).read_text(encoding="utf-8")
    if args.command == "mutate":
        mutations = tuple(name for name in args.mutations.split(",") if name)
        result = mutate_ir(text, seed=args.seed, mutations=mutations, rate=args.rate)
        Path(args.output).write_text(result.ir, encoding="utf-8")
        for name, count in result.applied.items():
            print(f"{name}: {count}")
        return 0
    if args.command == "recover":
        mutations = tuple(name for name in args.mutations.split(",") if name)
        gaps = recovery_gaps(text, _optimizer(args.passes), seeds=range(args.seeds),
                             mutations=mutations)
        counts = collections.Counter((gap.mutation, gap.function) for gap in gaps)
        shown = set()
        for gap in gaps:
            key = (gap.mutation, gap.function)
            if key in shown:
                continue
            shown.add(key)
            print(f"gap {gap.mutation} {gap.function} seeds={counts[key]}/{args.seeds}")
            for line in _diff(gap.expected, gap.actual, args.diff_lines):
                print("    " + line)
        print(f"recovery gaps: {len(counts)}")
        return 1 if gaps else 0
    changes = second_run_changes(text, _optimizer(args.passes))
    for name, (once, twice) in sorted(changes.items()):
        print(f"changed by second run: {name}")
        for line in _diff(once, twice, args.diff_lines):
            print("    " + line)
    print(f"functions changed by a second run: {len(changes)}")
    return 1 if changes else 0


if __name__ == "__main__":
    raise SystemExit(main())
