"""A dict or set that changes size while iterated raises CPython's error.

Every walk checks the size it started with at each step, including the
one that would end the walk: a typed ``for k in d`` loop and a
comprehension over a dict's key snapshot, ``for k, v in d.items()``
over the dict's entries, the dict and set iterators iter() makes (in a
loop, a generator or next()), and reversed(d). The RuntimeError is
"dictionary changed size during iteration" or "Set changed size during
iteration"; the iterator raises it again on every later step and an
exhausted one lets its dict go. The frame points at the iterable, as
CPython's FOR_ITER does.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

PROGRAM = textwrap.dedent(
    """
    import traceback


    def dict_grow():
        d = {1: 1}
        for k in d:
            d[k + 1] = 1


    def dict_shrink():
        d = {1: 1, 2: 2}
        for k in d:
            del d[k]


    def dict_last_step():
        d = {1: 1, 2: 2}
        seen = []
        for k in d:
            seen.append(k)
            if k == 2:
                d[3] = 3
        print(seen)


    def dict_same_size():
        d = {1: 1, 2: 2}
        out = []
        for k in d:
            out.append(k)
            d[k] = k * 10
        print(out, d)


    def dyn_dict_grow(d):
        for k in d:
            d[str(k) + "x"] = 1


    def set_grow():
        s = {1}
        for k in s:
            s.add(k + 1)


    def set_shrink():
        s = {1, 2, 3}
        for k in s:
            s.discard(k)


    def items_grow():
        d = {1: 1}
        for k, v in d.items():
            d[k + 10] = v


    def items_shrink():
        d = {1: 1, 2: 2}
        for k, v in d.items():
            del d[k]


    def iter_next():
        d = {1: 1, 2: 2}
        it = iter(d)
        print(next(it))
        d[5] = 5
        try:
            next(it)
        except RuntimeError as e:
            print("first", e)
        try:
            next(it)
        except RuntimeError as e:
            print("sticky", e)


    def iter_exhausted_then_grow():
        d = {1: 1}
        it = iter(d)
        print(list(it))
        d[2] = 2
        print(list(it))


    def set_iter_next():
        s = {1, 2}
        it = iter(s)
        next(it)
        s.add(9)
        try:
            next(it)
        except RuntimeError as e:
            print("set", e)


    def break_then_grow():
        d = {1: 1, 2: 2}
        for k in d:
            break
        d[7] = 7
        for k in d:
            pass
        print(sorted(d))


    def gen_over_dict():
        d = {1: 1}

        def g():
            for k in d:
                yield k

        out = []
        for x in g():
            out.append(x)
            d[x + 1] = 1
        print(out)


    for f in (dict_grow, dict_shrink, dict_last_step, dict_same_size, lambda: dyn_dict_grow({1: 1}),
              set_grow, set_shrink, items_grow, items_shrink, iter_next, iter_exhausted_then_grow,
              set_iter_next, break_then_grow, gen_over_dict):
        try:
            f()
            print("ok")
        except RuntimeError as e:
            print(type(e).__name__, e)
            traceback.print_exc()


    def comp_list():
        d = {1: 1, 2: 2}
        return [d.pop(k) for k in d]


    def comp_set():
        s = {1, 2}
        return {s.add(k + 5) for k in s}


    def comp_dict():
        d = {1: 1}
        return {k: d.setdefault(k + 1, 0) for k in d}


    def enum_dict():
        d = {1: 1}
        for i, k in enumerate(d):
            d[k + 1] = i


    def reversed_dict():
        d = {1: 1, 2: 2}
        for k in reversed(d):
            d[k + 5] = 1


    def zip_dict():
        d = {1: 1}
        for a, b in zip(d, [1, 2, 3]):
            d[a + 1] = b


    def gen_expr():
        d = {1: 1}
        return sum(d.setdefault(k + 1, 1) for k in d)


    for f in (comp_list, comp_set, comp_dict, enum_dict, reversed_dict, zip_dict, gen_expr):
        try:
            print(f.__name__, f())
        except RuntimeError as e:
            print(f.__name__, type(e).__name__, e)
    """
)


@pytest.mark.integration
def test_size_change_during_iteration_matches_cpython_natively(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "changed_size.py"
    binary = tmp_path / "changed_size.out"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    assert "first dictionary changed size during iteration" in expected.stdout
    assert "reversed_dict RuntimeError dictionary changed size" in expected.stdout
    assert "RuntimeError: Set changed size during iteration" in expected.stderr
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=60, env=environment,
    )
    assert native.returncode == 0, native.stdout + native.stderr
    assert native.stdout == expected.stdout
    assert native.stderr == expected.stderr
