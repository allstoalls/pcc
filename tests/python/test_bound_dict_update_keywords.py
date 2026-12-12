"""dict.update takes keyword arguments on every call path.

Library Reference, Mapping Types: update([other], **kwargs) applies
other first, then the keyword arguments; more than one positional
argument is a TypeError. A dict of unknown static type calls the bound
dict.update wrapper (py_obj_ops_dispatch._py_bound_method_entry),
which has no signature, so py_func rejected every keyword; it now
hands a bound dict.update to py_bound_dict_update_keywords. Typed
receivers, dict.update(d, ...), vars(obj).update(...) and a bound
method kept in a variable are covered too, beside dataclasses.replace
imported together with dataclass and field: that mixed import binds
no run-time replace, so its calls take the native lowering
(native_modules._register_native_builtin_import_from_aliases).
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest


SOURCE = '''from dataclasses import dataclass, field, replace


@dataclass
class Item:
    name: str
    tags: list = field(default_factory=list)
    count: int = 0


class Box:
    def __init__(self):
        self.size = 1


def show(d):
    print(sorted(d.items()))


def dynamic_update(d) -> None:
    d.update(a=1)
    show(d)
    d.update({"b": 2}, c=3)
    show(d)
    d.update([("d", 4)], d=40, e=5)
    show(d)
    d.update(**{"f": 6})
    show(d)
    bound = d.update
    bound(g=7)
    show(d)
    try:
        d.update({}, {}, h=8)
    except TypeError as exc:
        print("TypeError", exc)
    show(d)


def typed_update() -> None:
    t: dict[str, int] = {"x": 1}
    t.update(y=2)
    t.update({"z": 3}, w=4)
    print(sorted(t.items()))
    dict.update(t, v=5)
    print(sorted(t.items()))


def through_vars() -> None:
    b = Box()
    vars(b).update(size=9, extra=10)
    print(b.size, b.extra, sorted(vars(b)))


def replacements() -> None:
    i = Item("a", ["t"], 2)
    j = replace(i, count=3)
    print(i, j, j.tags is i.tags)
    kw = {"name": "c"}
    print(replace(i, **kw))


dynamic_update({})
typed_update()
through_vars()
replacements()
'''

EXPECTED = '''[('a', 1)]
[('a', 1), ('b', 2), ('c', 3)]
[('a', 1), ('b', 2), ('c', 3), ('d', 40), ('e', 5)]
[('a', 1), ('b', 2), ('c', 3), ('d', 40), ('e', 5), ('f', 6)]
[('a', 1), ('b', 2), ('c', 3), ('d', 40), ('e', 5), ('f', 6), ('g', 7)]
TypeError update expected at most 1 argument, got 2
[('a', 1), ('b', 2), ('c', 3), ('d', 40), ('e', 5), ('f', 6), ('g', 7)]
[('w', 4), ('x', 1), ('y', 2), ('z', 3)]
[('v', 5), ('w', 4), ('x', 1), ('y', 2), ('z', 3)]
9 10 ['extra', 'size']
Item(name='a', tags=['t'], count=2) Item(name='a', tags=['t'], count=3) True
Item(name='c', tags=['t'], count=2)
'''


def test_reference_output_matches_cpython(tmp_path):
    source = tmp_path / "bound_dict_update_keywords.py"
    source.write_text(SOURCE, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(source)], cwd=tmp_path,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result


@pytest.mark.integration
def test_bound_dict_update_keywords_native(tmp_path, monkeypatch, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_NO_AUTO_PCC1", "1")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source = tmp_path / "bound_dict_update_keywords.py"
    binary = tmp_path / "bound_dict_update_keywords"
    source.write_text(SOURCE, encoding="utf-8")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run(
        [str(binary)], cwd=tmp_path, env=environment,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result
