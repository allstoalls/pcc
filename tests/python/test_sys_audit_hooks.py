"""``sys.audit`` and ``sys.addaudithook`` run natively.

Neither had a native lowering, so every function that raised an audit event
(CPython's own ``http.client`` and ``urllib.request`` do) compiled to a
strict no-libpython stub. Both now call the function of the same name in the
owned ``_pcc_audit`` module, which keeps the hooks as CPython does: the
``sys.addaudithook`` event first, a hook that raises Exception there is left
out, each event reaches the hooks in order with its arguments as a tuple, and
a hook's exception propagates.
"""

from __future__ import annotations

import re
import subprocess
import sys

_SOURCE = '''
import sys
seen = []
def hook(event, args):
    if event in ("demo.event", "sys.addaudithook", "sub", "boom"):
        seen.append((type(event).__name__, event, args))
def loud(event, args):
    if event == "boom":
        raise ValueError("hook says no")
def refuse(event, args):
    if event == "sys.addaudithook":
        raise RuntimeError("refused")
def f(x):
    sys.audit("demo.event", x, 1)
    return x
print(f(3), seen)
sys.addaudithook(hook)
sys.addaudithook(loud)
print(sys.addaudithook(refuse))
sys.addaudithook(hook=hook)
print(f(4))
class S(str):
    pass
sys.audit(S("sub"))
try:
    sys.audit("boom", [1])
except ValueError as error:
    print("ValueError", error)
print(seen)
for bad in ((), (1,), (None, 2)):
    try:
        sys.audit(*bad)
    except TypeError as error:
        print("TypeError", error)
for bad in ("a" + chr(0) + "b", chr(0xD800), chr(0) + chr(0xD800)):
    try:
        sys.audit(bad)
    except (ValueError, UnicodeEncodeError) as error:
        print(type(error).__name__, error)
try:
    sys.audit("e", k=1)
except TypeError as error:
    print("TypeError", error)
for args, kwargs in (((1, 2), {}), ((), {"x": 1}), ((1,), {"hook": 2})):
    try:
        sys.addaudithook(*args, **kwargs)
    except TypeError as error:
        print("TypeError", error)
'''

_EXPECTED = [
    '3 []',
    'None',
    '4',
    'ValueError hook says no',
    "[('str', 'sys.addaudithook', ()), ('str', 'sys.addaudithook', ()), ('str', 'sys.addaudithook', ()), ('str', 'demo.event', (4, 1)), ('str', 'sub', ()), ('str', 'boom', ([1],))]",
    'TypeError audit expected at least 1 argument, got 0',
    'TypeError audit() argument 1 must be str, not int',
    'TypeError audit() argument 1 must be str, not None',
    'ValueError embedded null character',
    "UnicodeEncodeError 'utf-8' codec can't encode character '\\ud800' in position 0: surrogates not allowed",
    "UnicodeEncodeError 'utf-8' codec can't encode character '\\ud800' in position 1: surrogates not allowed",
    'TypeError sys.audit() takes no keyword arguments',
    'TypeError addaudithook() takes at most 1 argument (2 given)',
    "TypeError addaudithook() missing required argument 'hook' (pos 1)",
    'TypeError addaudithook() takes at most 1 argument (2 given)',
]

# ``from sys import audit`` and ``sys.audit`` as a value read pcc's own sys
# module, whose functions delegate to the same hooks.
_VALUE_SOURCE = '''
from sys import audit, addaudithook
import sys as s
seen = []
addaudithook(lambda event, args: seen.append((event, args)) if event.startswith("e") else None)
def f(x):
    audit("e1", x)
    s.audit("e2")
    g = s.audit
    g("e3", 3)
    h = s.addaudithook
    print(callable(g), callable(h), g is s.audit)
f(1)
print(seen)
'''

_VALUE_EXPECTED = [
    'True True True',
    "[('e1', (1,)), ('e2', ()), ('e3', (3,))]",
]


def test_sys_audit_calls_lower_natively(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "audit_hooks.py"
    out = tmp_path / "audit_hooks.ll"
    src.write_text(_SOURCE, encoding="utf-8")
    compile_python(
        str(src), str(out), emit_llvm_only=True, ir_scaffold_mode="on", recursive_stdlib=True,
    )
    text = out.read_text(encoding="utf-8")
    assert "@.pcc.compiled.mod._pcc_audit" in text
    assert re.search(r"call [^\n]*@py_cpy_", text) is None


def test_sys_audit_hooks_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "audit_hooks.py"
    exe = tmp_path / "audit_hooks.out"
    src.write_text(_SOURCE, encoding="utf-8")
    compile_python(str(src), str(exe), ir_scaffold_mode="on", backend="self")
    run = subprocess.run([str(exe)], text=True, capture_output=True, timeout=60)
    reference = subprocess.run(
        [sys.executable, str(src)], text=True, capture_output=True, timeout=60, check=True
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout == reference.stdout
    assert run.stdout.splitlines() == _EXPECTED


def test_sys_audit_values_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "audit_values.py"
    exe = tmp_path / "audit_values.out"
    src.write_text(_VALUE_SOURCE, encoding="utf-8")
    compile_python(str(src), str(exe), ir_scaffold_mode="on", backend="self")
    run = subprocess.run([str(exe)], text=True, capture_output=True, timeout=60)
    reference = subprocess.run(
        [sys.executable, str(src)], text=True, capture_output=True, timeout=60, check=True
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout == reference.stdout
    assert run.stdout.splitlines() == _VALUE_EXPECTED
