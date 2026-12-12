"""Builtins over a mapping must iterate its KEYS, not index it positionally.

The generic ``set(iterable)`` lowering walked the source with
``py_obj_len`` + ``py_obj_getitem(src, i)``.  For a dict that indexing is a
KEY lookup for 0, 1, 2 …, so a string-keyed mapping produced an EMPTY set
with no error — a silent wrong answer, not a fallback.

It stayed invisible because CPython answers ``frozenset(some_dict)``
natively, so only pcc-compiled code was affected.  Inside pcc1's own
backend that made ``frozenset(managed_origins)`` empty in
``build_function_stack_map_plan``, which tracked no managed SSA values and
therefore emitted **zero** managed-value reloads: emitting one real module
gave 0 reload triples under pcc1 against 1200 under host pcc, for
byte-different assembly from the same IR.

Sweeping the rest of the family from the same probe found three more sites
with the identical defect, two of them equally silent:

    set(d) / frozenset(d)   empty set          (silent)
    dict(d)                 empty dict         (silent)
    any(d) / all(d)         False / False      (silent)
    zip(d, ...)             KeyError           (loud, still wrong)

`list(d)`, `tuple(d)`, `sorted(d)`, comprehensions, `for k in d`,
`enumerate(d)`, `in`, `.keys()/.values()/.items()` and `str.join(d)` were
already correct. `min(d)` / `max(d)` / `sum(d)` are not implemented in the
no-libpython closure and fail closed with a NameError, which is a capability
gap rather than this defect.
"""
from __future__ import annotations

import re
import subprocess
import textwrap
from pathlib import Path

import pytest


_REPO_ROOT = Path(__file__).absolute().parents[2]
_BUILD = _REPO_ROOT / "build"
_BUILD.mkdir(parents=True, exist_ok=True)


_PROGRAM = """
    def build() -> dict:
        d: dict = {}
        d["a"] = 1
        d["b"] = 2
        d["c"] = 3
        return d


    def main() -> None:
        d = build()
        print(len(frozenset(d)))
        print(len(set(d)))
        print(len(frozenset(d.keys())))
        print(len(list(d)))
        print(sorted(set(d))[0])


    main()
"""


def _compile_to_ll(source: str, name: str) -> str:
    from pcc.frontends.python.pipeline import compile_python

    src = _BUILD / f"{name}.py"
    out = _BUILD / f"{name}.ll"
    src.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    return out.read_text(encoding="utf-8")


def _function_body(ir_text: str, fn_name_suffix: str) -> str | None:
    pattern = re.compile(
        r"define\s+[^\n]*?@[A-Za-z0-9_]*"
        + re.escape(fn_name_suffix)
        + r"\s*\([^)]*\)[^{]*\{(.+?)\n\}",
        re.DOTALL,
    )
    match = pattern.search(ir_text)
    return match.group(1) if match else None


@pytest.mark.parametrize("call", ["set", "frozenset"])
def test_set_from_dict_lowers_through_dict_keys(call):
    # The set is built by iterating the mapping: the run-time iteration
    # protocol (py_set_from_iterable, or py_frozenset_from_iterable, which
    # freezes its result) or an explicit keys list. Positional indexing is
    # what produced the empty set; a mapping must never reach it.
    ir_text = _compile_to_ll(
        f"""
        def f(d: dict) -> object:
            return {call}(d)
        """,
        "set_from_dict_keys_" + call,
    )
    body = _function_body(ir_text, "_f")
    assert body is not None
    assert ("@py_set_from_iterable" in body or "@py_frozenset_from_iterable" in body
            or "@py_dict_keys" in body), body
    assert "@py_obj_getitem" not in body, body


def test_set_and_frozenset_of_dict_have_dict_length(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(textwrap.dedent(_PROGRAM).lstrip(), encoding="utf-8")
    compile_python(
        str(src),
        str(exe),
        ir_scaffold_mode="on",
        backend="self",
    )
    native = subprocess.run(
        [str(exe)], capture_output=True, text=True, timeout=60,
    )
    assert native.returncode == 0, native.stderr
    assert native.stdout.split() == ["3", "3", "3", "3", "a"], native.stdout


@pytest.mark.parametrize("call", ["set", "frozenset"])
def test_dict_keys_survive_a_non_string_key(tmp_path, call):
    from pcc.frontends.python.pipeline import compile_python

    # Integer keys are the case the broken lowering could accidentally get
    # right: py_obj_getitem(d, 0) really does find the key 0.  Use keys that
    # are ints but not 0..n-1 so a positional walk still cannot pass.
    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(
        textwrap.dedent(
            f"""
            def main() -> None:
                d: dict = {{}}
                d[10] = "x"
                d[20] = "y"
                out = {call}(d)
                print(len(out))
                print(10 in out)
                print(0 in out)


            main()
            """
        ).lstrip(),
        encoding="utf-8",
    )
    compile_python(
        str(src),
        str(exe),
        ir_scaffold_mode="on",
        backend="self",
    )
    native = subprocess.run(
        [str(exe)], capture_output=True, text=True, timeout=60,
    )
    assert native.returncode == 0, native.stderr
    assert native.stdout.split() == ["2", "True", "False"], native.stdout


_FAMILY = """
    def build() -> dict:
        d: dict = {}
        d["b"] = 2
        d["a"] = 1
        d["c"] = 3
        return d


    def main() -> None:
        d = build()
        print(len(dict(d)))
        print("a" in dict(d))
        print(any(d))
        print(all(d))
        zipped: int = 0
        for a, b in zip(d, d):
            zipped = zipped + 1
        print(zipped)
        print(len(list(zip(d, d))))


    main()
"""


def test_mapping_builtin_family_matches_cpython(tmp_path):
    """dict(), any(), all() and zip() over a mapping iterate its keys."""
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(textwrap.dedent(_FAMILY).lstrip(), encoding="utf-8")
    compile_python(
        str(src),
        str(exe),
        ir_scaffold_mode="on",
        backend="self",
    )
    native = subprocess.run(
        [str(exe)], capture_output=True, text=True, timeout=60,
    )
    assert native.returncode == 0, native.stderr
    # Every one of these was wrong before the sweep: 0, False, False, False,
    # and the two zips raised KeyError.
    assert native.stdout.split() == [
        "3", "True", "True", "True", "3", "3",
    ], native.stdout


# ---------------------------------------------------------------------------
# Ownership. Whatever a mapping builtin materialises (a keys list, per-entry
# key and value references, zip tuples) must be released. Lowering moved from
# compile-time keys lists released with pcc_gc_release to the run-time
# iteration protocol and slot-owned roots, so count finalizers instead of IR
# calls: every key and value dies exactly once when the mapping does. A
# leaked reference keeps its object alive and its finalizer never runs.
# ---------------------------------------------------------------------------


_RELEASE = """
    import gc

    deleted = []


    class Key:
        def __init__(self, n):
            self.n = n

        def __hash__(self):
            return self.n

        def __eq__(self, other):
            return isinstance(other, Key) and other.n == self.n

        def __del__(self):
            deleted.append(self.n)


    class Value:
        def __init__(self, n):
            self.n = n

        def __del__(self):
            deleted.append(-self.n)


    def build():
        d = {}
        d[Key(1)] = Value(1)
        d[Key(2)] = Value(2)
        d[Key(3)] = Value(3)
        return d


    # The pins this replaces covered a dict-typed source; zip() over a dyn
    # mapping is a separate, fail-closed gap (zip lowers by position).
    def use(kind: int, d: dict) -> int:
        if kind == 0:
            return len(frozenset(d))
        if kind == 1:
            return len(set(d))
        if kind == 2:
            return len(dict(d))
        if kind == 3:
            return 1 if any(d) else 0
        if kind == 4:
            return 1 if all(d) else 0
        return len(list(zip(d, d)))


    def main():
        kind = 0
        while kind < 6:
            while deleted:
                deleted.pop()
            d = build()
            total = 0
            index = 0
            while index < 4:
                total = total + use(kind, d)
                index = index + 1
            d = None
            gc.collect()
            print(kind, total, sorted(deleted))
            kind = kind + 1


    main()
"""


def test_mapping_builtins_release_every_key_and_value(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(textwrap.dedent(_RELEASE).lstrip(), encoding="utf-8")
    compile_python(str(src), str(exe), ir_scaffold_mode="on", backend="self")
    native = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
    assert native.returncode == 0, native.stderr
    every = "[-3, -2, -1, 1, 2, 3]"
    assert native.stdout.splitlines() == [
        "0 12 " + every, "1 12 " + every, "2 12 " + every,
        "3 4 " + every, "4 4 " + every, "5 12 " + every,
    ], native.stdout


_STRICT_ZIP = """
    def build() -> dict:
        d: dict = {}
        d["a"] = 1
        d["b"] = 2
        return d


    def main() -> None:
        d = build()
        n: int = 0
        for a, b in zip(d, d, strict=True):
            n = n + 1
        print(n)
        print(len(list(zip(d, d, strict=True))))


    main()
"""


def test_strict_zip_over_a_mapping_still_lowers(tmp_path):
    """zip(mapping, ..., strict=True) must reach a lowering, not fall off both.

    The for-loop rewrite accepts `strict` and drops it, and now declines
    mapping sources; the generic zip builtin used to reject every kwarg.  The
    combination reached neither and died at runtime with
    `NameError: name 'zip' is not defined`.
    """
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(textwrap.dedent(_STRICT_ZIP).lstrip(), encoding="utf-8")
    compile_python(
        str(src),
        str(exe),
        ir_scaffold_mode="on",
        backend="self",
    )
    native = subprocess.run(
        [str(exe)], capture_output=True, text=True, timeout=60,
    )
    assert native.returncode == 0, native.stderr
    assert native.stdout.split() == ["2", "2"], native.stdout
