"""Regression: owned locals re-bound to a fresh alloca keep a GC frame root.

Root cause (pproxy pcc1 worker BAD_INCREF on gc3/gc4): frontend owned-local
bookkeeping was NAME-keyed while physical storage is ALLOCA-keyed. When one
local name got a second alloca inside one function (scope pop -> fresh env
slot), ``_ensure_owned_local_gc_root`` could skip the new root, and the
owned-flag cache could also reuse the old same-name flag for the new physical
slot. The moving backends' relocation remap then could not heal every slot,
or a stale true owned flag could release a fresh/uninitialized slot.

The compile below reproduces the shape (``for i, lhs in enumerate(...)``
binding then a later ``lhs = elems[i]`` rebinding). The assertions check the
emitted IR invariants that were violated before the fix:

* every ptr alloca that is ever frame-left is also frame-entered
  (pre-fix: the second ``lhs`` alloca had leaves but no enter), and
* every path enters and leaves each slot in balance: one set of live
  roots per program point, a leave only of a live root, none at a return
  (roots are entered where their scope begins, so a path-wide check is
  needed), and
* every distinct same-name ``lhs`` alloca has its own owned flag.
"""

from __future__ import annotations

import os
import re
import subprocess

from pathlib import Path

from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.pipeline_targets import host_target_triple


def _repo_root() -> Path:
    cur = Path(__file__).resolve().parent
    while cur != cur.parent:
        if (cur / "AGENTS.md").exists():
            return cur
        cur = cur.parent
    raise RuntimeError("AGENTS.md not found walking up")


REPO = _repo_root()

_SNIPPET = """
def scan(elems: list) -> int:
    # Tuple-unpack comprehension targets are owned+rooted while the
    # comprehension compiles, and the comprehension saves/restores env
    # afterwards: the name ``lhs`` then has NO env slot while it stays in
    # the compile-time rooted-name set -- the exact precondition for the
    # bug (mirrors assignment_statement_lowering's own source).
    names = [lhs for i, lhs in enumerate(elems) if lhs is not None]
    count = len(names)
    ok = True
    i = 0
    while i < len(elems):
        # Re-binding creates a FRESH alloca for ``lhs``; pre-fix it was
        # owned-flag managed but never frame-registered.
        lhs = elems[i]
        if lhs is None:
            ok = False
            break
        i += 1
    if ok:
        count += 1
    return count


def main() -> int:
    xs = ["a", "b", "c"]
    print(scan(xs))
    return 0
"""


def _compile_and_dump(tmp_path: Path) -> str:
    src = tmp_path / "rebound_local_probe.py"
    src.write_text(_SNIPPET)
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(src),
            "-o",
            str(tmp_path / "rebound_local_probe_bin"),
        ],
        cwd=REPO,
        env=env,
        text=True,
        capture_output=True,
        timeout=240,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    # An IR dump now records the indexed module, so read the textual form.
    ir_path = tmp_path / "rebound_local_probe.ll"
    compile_python(str(src), str(ir_path), emit_llvm_only=True, backend="self",
                   ir_scaffold_mode="on", target_triple=host_target_triple())
    text = ir_path.read_text(encoding="utf-8")
    assert "@user_rebound_local_probe_scan(" in text
    return text


def _function_body(text: str, marker: str) -> list[str]:
    lines = text.splitlines()
    start = next(
        i for i, ln in enumerate(lines) if ln.startswith("define") and marker in ln
    )
    end = next(j for j in range(start + 1, len(lines)) if lines[j] == "}")
    return lines[start:end]


def test_rebound_owned_local_slots_have_balanced_frame_roots(tmp_path) -> None:
    text = _compile_and_dump(tmp_path)
    body = _function_body(text, "@user_rebound_local_probe_scan(")

    bitcasts: dict[str, str] = {}
    for ln in body:
        m = re.match(r'\s*%([\w."]+) = bitcast ptr %([\w."]+) to ptr', ln)
        if m:
            bitcasts[m.group(1)] = m.group(2)

    _ENTER = re.compile(r'@pcc_gc_frame_enter(?:_lifo)?(?:_local)?(?:_mapped)?'
                        r'\(ptr [%@][\w."]+, ptr %([\w."]+)\)')
    _LEAVE = re.compile(r'@pcc_gc_frame_leave(?:_lifo)?(?:_local)?(?:_mapped)?'
                        r'\(ptr %([\w."]+)\)')
    order = ["entry"]
    blocks: dict[str, list[str]] = {"entry": []}
    for ln in body[1:]:
        if not ln.strip():
            continue
        mbb = re.match(r'([A-Za-z0-9_."]+):\s*$', ln)
        if mbb:
            order.append(mbb.group(1))
            blocks[mbb.group(1)] = []
            continue
        blocks[order[-1]].append(ln.strip())

    enters: dict[str, int] = {}
    leave_blocks: dict[str, set[str]] = {}
    for name, lines in blocks.items():
        for ln in lines:
            # The frame map is a global, passed directly or through an alias.
            menter = _ENTER.search(ln)
            if menter:
                slot = bitcasts.get(menter.group(1), menter.group(1))
                enters[slot] = enters.get(slot, 0) + 1
            mleave = _LEAVE.search(ln)
            if mleave:
                slot = bitcasts.get(mleave.group(1), mleave.group(1))
                leave_blocks.setdefault(slot, set()).add(name)

    # Invariant 1 (the regression): a slot with any frame_leave must have a
    # frame_enter. Pre-fix the rebound ``lhs`` alloca violated this.
    for slot, left_in in leave_blocks.items():
        assert enters.get(slot, 0) >= 1, (
            f"slot {slot} is frame-left in {sorted(left_in)} but never "
            "frame-entered (rebound owned local lost its GC root)"
        )

    # Invariant 2: a root is entered where its scope begins (the lifo and
    # local entries), not all in the entry block, and
    # pcc_gc_local_frame_leave removes a root wherever it sits in the
    # thread's root list. So the frame state is the set of entered, not yet
    # left roots at each program point: every edge into a block brings the
    # same set, a leave removes a live root, and a return leaves none. A
    # root still live at the return names a dead frame's slot.
    registered = set(enters)
    live_at: dict[str, frozenset] = {"entry": frozenset()}
    pending = ["entry"]
    while pending:
        name = pending.pop()
        live = set(live_at[name])
        for ln in blocks[name]:
            menter = _ENTER.search(ln)
            if menter:
                slot = bitcasts.get(menter.group(1), menter.group(1))
                assert slot not in live, (name, "entered twice", slot)
                live.add(slot)
                continue
            mleave = _LEAVE.search(ln)
            if mleave:
                slot = bitcasts.get(mleave.group(1), mleave.group(1))
                assert slot in live, (name, "left while not entered", slot)
                live.remove(slot)
        terminator = blocks[name][-1]
        if terminator.startswith("ret"):
            assert not live, (
                f"return from {name} leaves {sorted(live)} registered; "
                "their slots dangle into a dead frame"
            )
        for target in re.findall(r'label %([\w."]+)', terminator):
            if target not in live_at:
                live_at[target] = frozenset(live)
                pending.append(target)
            else:
                assert live_at[target] == live, (
                    f"{target} is reached with different live roots",
                    sorted(live_at[target] ^ live),
                )

    # The probe shape must actually exercise the re-bind: the while-loop's
    # ``lhs`` slot must be registered (pre-fix it was managed but unrooted,
    # so it appeared only in leave_blocks -- caught by invariant 1 -- or in
    # no frame call at all while still being flag-released).
    lhs_slots = [slot for slot in registered if slot.startswith("lhs.addr")]
    assert lhs_slots, (
        f"expected the re-bound ``lhs`` alloca to be frame-registered, got "
        f"registered={sorted(registered)}"
    )

    lhs_allocas = {
        m.group(1)
        for ln in body
        for m in [re.match(r'\s*%([\w."]+) = alloca ptr', ln)]
        if m and m.group(1).startswith("lhs.addr")
    }
    # A flag is an ``alloca i1`` before promotion and a phi chain after it
    # (lhs.owned.<n>.phi.<k>); either way it has one base name.
    lhs_owned_flags = {
        m.group(1)
        for ln in body
        for m in re.finditer(r'%(lhs\.owned\.\d+)\b', ln)
    }
    assert len(lhs_owned_flags) >= len(lhs_allocas), (
        "same-named owned locals rebound to distinct allocas must not share "
        f"one owned flag: lhs_allocas={sorted(lhs_allocas)} "
        f"lhs_owned_flags={sorted(lhs_owned_flags)}"
    )


def _typed_module(source: str, name: str):
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python import type_infer

    return type_infer.infer_module(parse_and_lift(source, f"<{name}>", name))


def test_module_override_resets_gc_root_slot_registries() -> None:
    from pcc.frontends.python.codegen import layer1

    first = _typed_module(
        """
def main() -> int:
    return 0
""",
        "first_module",
    )
    second = _typed_module(
        """
def main() -> int:
    return 1
""",
        "second_module",
    )
    codegen = layer1.L1CodeGen(first, ir_scaffold_mode="on")
    codegen._fn_gc_root_slot_registry = {"old_function": [object()]}
    codegen._fn_err_exit_gc_root_slots = {"old_function": [object()]}
    codegen._fn_gc_root_exit_sites = {"old_function": [object()]}

    codegen.generate(second)

    assert "old_function" not in codegen._fn_gc_root_slot_registry
    assert "old_function" not in codegen._fn_err_exit_gc_root_slots
    assert "old_function" not in codegen._fn_gc_root_exit_sites
