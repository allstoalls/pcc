"""Function-local ``from M import f`` bindings in native, no-libpython code.

A function-local from-import of a native sibling export used to lower to a
static direct-call alias registered module-wide.  The alias ignored control
flow and outlived the function:

* ``if c: from .a import f`` / ``else: from .b import f`` followed by ``f()``
  after the join raised ``AttributeError`` (relative) or silently called
  ``b.f`` on the ``a`` path (absolute);
* the same shape inside a loop crashed the self-backend emit worker;
* a branch that binds the name by assignment left the import path's local
  slot NULL (``py_obj_call received NULL callable``);
* a function-local import overwrote the module's own ``f`` for functions
  emitted later;
* the import of a decorated function reserved an empty module slot and left the
  local name unbound, and a call of an imported ``max`` read the builtin;
* an importer called the function under the decorator when the decorator was a
  call of a factory or an imported name.

Names with more than one provider or binding now get the executing runtime
binding, and overwritten module aliases are restored when the function ends.
"""
from __future__ import annotations

import os
import subprocess


_PROVIDER_A = "def assemble_file(text):\n    return 'a:' + text\n"
_PROVIDER_B = (
    "def assemble_file(text, phase_timing=None):\n"
    "    if phase_timing is not None:\n"
    "        return 'b-timed:' + text\n"
    "    return 'b:' + text\n"
)
_CONSUMER = '''\
import pkg.c
from pkg.c import cached, identity, tagged, traced as outer


def assemble_file(text):
    return "mod:" + text


def relative_after_join(text, target):
    if target == "a":
        from .a import assemble_file
    else:
        from .b import assemble_file
    return assemble_file(text)


def absolute_after_join(text, target):
    if target == "a":
        from pkg.a import assemble_file
    else:
        from pkg.b import assemble_file
    return assemble_file(text)


def loop_rebinding(text):
    out = []
    for target in ("a", "b"):
        if target == "a":
            from .a import assemble_file
        else:
            from .b import assemble_file
        out.append(assemble_file(text))
    return ",".join(out)


def import_or_assignment(text, target):
    if target == "a":
        from .b import assemble_file
    else:
        from .b import assemble_file as other
        assemble_file = other
    return assemble_file(text, phase_timing=1)


def local_import_first(text):
    from .a import assemble_file
    return assemble_file(text)


def module_function_after(text):
    return assemble_file(text)


def decorated(values):
    from pkg import max, all, min, traced

    def nested(value):
        return max(value), all(value)
    try:
        if values:
            return max(values), all(values), min(values), traced(values), nested(values)
    except TypeError:
        return None


def builtins_after(values):
    return max(values), all(values), min(values)


def module_level(values):
    first = cached(values[0]) is cached(values[0])
    return outer(values), pkg.c.max(values), tagged(values), identity(values), first, outer.__name__
'''
_PACKAGE = '''\
from .c import *
'''
_PROVIDER_C = '''\
import functools
from .d import tag, same

__all__ = ["max", "all", "min", "traced"]


def dispatch(name):
    def wrap(function):
        @functools.wraps(function)
        def inner(*args, **kwargs):
            return name, function(*args, **kwargs)
        return inner
    return wrap


@dispatch("m")
def max(values):
    return len(values)


@dispatch("a")
def all(values):
    return values[0]


def min(values):
    return "min", values[-1]


@dispatch("t")
def traced(values):
    return max(values)


@tag
def tagged(values):
    return values[1]


@same
def identity(values):
    return values[2]


@functools.lru_cache(maxsize=None)
def cached(value):
    return [value]
'''
_PROVIDER_D = '''\
def tag(function):
    return lambda values: ("tag", function(values))


def same(function):
    return function
'''
_MAIN = '''\
from pkg import mod


def main():
    print(mod.relative_after_join("x", "a"))
    print(mod.relative_after_join("x", "b"))
    print(mod.absolute_after_join("x", "a"))
    print(mod.absolute_after_join("x", "b"))
    print(mod.loop_rebinding("x"))
    print(mod.import_or_assignment("x", "a"))
    print(mod.import_or_assignment("x", "b"))
    print(mod.local_import_first("x"))
    print(mod.module_function_after("x"))
    print(mod.decorated([4, 9, 2]))
    print(mod.builtins_after([4, 9, 2]))
    print(mod.module_level([4, 9, 2]))


main()
'''
_EXPECTED = [
    "a:x",
    "b:x",
    "a:x",
    "b:x",
    "a:x,b:x",
    "b-timed:x",
    "b-timed:x",
    "a:x",
    "mod:x",
    "(('m', 3), ('a', 4), ('min', 2), ('t', ('m', 3)), (('m', 3), ('a', 4)))",
    "(9, True, 2)",
    "(('t', ('m', 3)), ('m', 3), ('tag', 9), 2, True, 'traced')",
]


def test_function_local_from_imports_follow_control_flow_and_scope(tmp_path):
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text(_PACKAGE, encoding="utf-8")
    (package / "c.py").write_text(_PROVIDER_C, encoding="utf-8")
    (package / "d.py").write_text(_PROVIDER_D, encoding="utf-8")
    (package / "a.py").write_text(_PROVIDER_A, encoding="utf-8")
    (package / "b.py").write_text(_PROVIDER_B, encoding="utf-8")
    (package / "mod.py").write_text(_CONSUMER, encoding="utf-8")
    main = tmp_path / "main.py"
    main.write_text(_MAIN, encoding="utf-8")
    exe = tmp_path / "bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    built = subprocess.run(
        ["uv", "run", "pcc", "--backend", "self", "--ir-scaffold=on", str(main), "-o", str(exe)],
        text=True, capture_output=True, timeout=600, env=env,
    )
    assert built.returncode == 0, built.stdout + built.stderr
    ran = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=60, cwd=tmp_path, env=env,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert ran.stdout.splitlines() == _EXPECTED
