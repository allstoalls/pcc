"""dict literal with ** unpacking ({**d, **e}) under strict no-libpython.

`{**d, **e}` (and `{**d, "k": v}`) raised a runtime `NameError: name '**' is not
defined`: the lift encodes a `**mapping` splat as a pair whose key is the
sentinel Name("**"), but `_emit_dict_literal` emitted that sentinel as a real
key lookup. Fix: a splat-aware dict builder (`_emit_dict_literal_with_splat`)
that merges mappings (not iterables of pairs) in source order, including
when the whole display is an operand of a call.
Runs under ``--backend self`` in DEFAULT runtime mode.
"""
from __future__ import annotations
import os
import subprocess
import sys


def _run(tmp_path, source):
    src = tmp_path / "p.py"
    src.write_text(source, encoding="utf-8")
    exe = tmp_path / "p_bin"
    b = subprocess.run(
        ["uv", "run", "pcc", "--backend", "self", "--ir-scaffold=on", str(src), "-o", str(exe)],
        text=True, capture_output=True, timeout=420,
    )
    assert b.returncode == 0, b.stderr
    env = dict(os.environ, PATH="", PCC_HOST_PYTHON="/usr/bin/false", PCC_HOST_PCC="/usr/bin/false")
    r = subprocess.run([str(exe)], text=True, capture_output=True, timeout=30, env=env)
    assert (r.returncode, r.stderr) == (0, ""), (r.stdout, r.stderr)
    return r.stdout


def test_display_and_call_operand_use_mapping_slots(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "displays.py"
    src.write_text(
        "def merge(m, sink):\n"
        "    value = {**m, 'a': 1}\n"
        "    return sink({**value, **m})\n"
    )
    out = src.with_suffix(".ll")
    compile_python(str(src), str(out), emit_llvm_only=True, ir_scaffold_mode="on")
    calls = [line for line in out.read_text().splitlines() if "call " in line]
    assert sum("@py_dict_merge_mapping_slots(" in line for line in calls) == 3
    assert not any("@py_dict_update" in line for line in calls)


def test_dict_merge_splat_no_libpython(tmp_path):
    out = _run(tmp_path,
        "def main():\n"
        "    d = {'a': 1}\n"
        "    e = {'b': 2}\n"
        "    print(sorted({**d, **e}.items()))\n"          # [('a', 1), ('b', 2)]
        "    print(sorted({**d, 'c': 3}.items()))\n"        # [('a', 1), ('c', 3)]
        "    print(sorted({'x': 0, **d, **e}.items()))\n"   # [('a', 1), ('b', 2), ('x', 0)]
        "    print({**d, 'a': 99})\n"                        # {'a': 99}  (later wins)
        "    print({**{'a': 1}, **{'a': 2}})\n"             # {'a': 2}
        "    base = {'host': 'x', 'port': 80}\n"
        "    print(sorted({**base, 'port': 443}.items()))\n"  # [('host', 'x'), ('port', 443)]
        "    print(sorted({'k': 1, 'm': 2}.items()))\n"     # [('k', 1), ('m', 2)] (regression)
        "main()\n")
    assert out.split("\n")[:7] == [
        "[('a', 1), ('b', 2)]",
        "[('a', 1), ('c', 3)]",
        "[('a', 1), ('b', 2), ('x', 0)]",
        "{'a': 99}",
        "{'a': 2}",
        "[('host', 'x'), ('port', 443)]",
        "[('k', 1), ('m', 2)]",
    ], out


def test_mapping_only_display_matches_cpython(tmp_path):
    # Language Reference 6.2.7: unlike update(), ** requires a mapping.
    program = '''import gc

class Mapping:
    @property
    def keys(self):
        print("lookup")
        gc.collect()
        return self.get_keys

    def get_keys(self):
        print("keys")
        return ("x", 7)

    def __getitem__(self, key):
        gc.collect()
        print("get", key)
        return key

class Broken:
    def keys(self):
        raise AttributeError("inside keys")

class InvalidKeys:
    def __init__(self, result):
        self.result = result

    def keys(self):
        return self.result

class RefusesIteration:
    def __iter__(self):
        raise TypeError("cannot start")

class FailsDuringIteration:
    def __iter__(self):
        yield "x"
        raise TypeError("inside next")

class Failing:
    def keys(self):
        return [1, 2]
    def __getitem__(self, k):
        if k == 2:
            raise ValueError("inside getitem")
        return k

def end():
    print("end")
    return 9

def display(m):
    try:
        out = {"x": 1, **m, "x": end()}
        print(out)
    except (TypeError, AttributeError, ValueError) as exc:
        print(type(exc).__name__, exc)

display(Mapping())
print(len({**Mapping()}))
display([("key", 42)])
display(3)
display(None)
display(Broken())
display(Failing())
for value in (123, RefusesIteration(), FailsDuringIteration()):
    m = InvalidKeys(value)
    display(m)
    d = {"before": 1}
    try:
        d.update(m)
    except TypeError as exc:
        print(exc, d)
gc.collect()
d = {}
d.update([("key", 42)])
d.update(Mapping())
print(d)
'''
    expected = subprocess.run([sys.executable, "-c", program], text=True,
                              capture_output=True, timeout=30, check=True)
    assert _run(tmp_path, program) == expected.stdout
