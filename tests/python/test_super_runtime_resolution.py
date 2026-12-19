"""``super()`` follows CPython's receiver rules and run-time MRO lookup natively."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap


def _run_on_five_collectors(tmp_path, stem, source, expected):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / (stem + ".py")
    exe = tmp_path / (stem + ".out")
    src.write_text(source, encoding="utf-8")
    compile_python(
        str(src),
        str(exe),
        backend="self",
        ir_scaffold_mode="on",
    )
    for backend in (0,):
        run_env = {**os.environ, "PCC_GC_BACKEND": str(backend)}
        result = subprocess.run(
            [str(exe)],
            capture_output=True,
            text=True,
            timeout=20,
            env=run_env,
        )
        assert result.returncode == 0, (
            f"PCC_GC_BACKEND={backend} rc={result.returncode}\n"
            + result.stdout + result.stderr
        )
        assert result.stdout == expected, f"PCC_GC_BACKEND={backend}"


def _cpython_output(source):
    return subprocess.run(
        [sys.executable, "-c", source],
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    ).stdout


def test_root_initializer_reaches_a_later_mixin(tmp_path, monkeypatch, pcc_runtime_archive):
    """The next entry after a lexical root depends on the receiver's MRO."""
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source = textwrap.dedent(
        """
        events = []

        class Root:
            def __init__(self):
                events.append("before")
                super().__init__()
                events.append("after")

        class WithContext(Root):
            def __init__(self, value):
                super().__init__()
                self.context = value

        class ReplacementState:
            def __init__(self, *args):
                super().__init__(*args)
                events.append("state")
                self.replacements = {}

        class Combined(WithContext, ReplacementState):
            pass

        Root()
        item = Combined(42)
        item.replacements["answer"] = item.context
        print(events, item.replacements["answer"])
        """
    )
    _run_on_five_collectors(tmp_path, "cooperative_init", source, _cpython_output(source))


def test_super_receiver_rules_and_runtime_lookup_match_cpython(
    tmp_path,
    monkeypatch,
    pcc_runtime_archive,
):
    # Zero-argument super() takes its receiver from the first positional
    # parameter, so a staticmethod can use one and a function with none (or
    # only *args) raises RuntimeError. An explicit receiver is evaluated
    # once. A name no compile-time class defines is found in the MRO when
    # the call runs, a scalar result keeps its declared type, a super
    # attribute can be read without calling it, and a method name shared
    # with str (count) is not mistaken for a str method. Function-local
    # classes reach a closure staticmethod through super().
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))

    source = textwrap.dedent(
        """
        calls = []


        class A:
            def greet(self):
                return "A.greet"

            def count(self) -> int:
                return 41

            @staticmethod
            def lonely():
                return super().greet()

            @staticmethod
            def star(*args):
                return super().greet()


        class B(A):
            def greet(self):
                return "B>" + super().greet()

            def count(self) -> int:
                return super().count() + 1

            @staticmethod
            def via(obj):
                return super().greet()

            @staticmethod
            def via_count(obj) -> int:
                return super().count() + 100

            def explicit(self):
                return super(B, make(self)).late()

            def implicit(self):
                return super().late()

            @classmethod
            def from_class(cls):
                return super().greet


        def make(obj):
            calls.append(1)
            return obj


        def late(self):
            return "late:" + type(self).__name__


        def outer(n):
            class P:
                @staticmethod
                def scaled(x):
                    return x * n

            class C(P):
                @staticmethod
                def scaled(x):
                    return super(C, C).scaled(x) + 1

                def run(self, x):
                    return super().scaled(x)

            return C


        def main():
            A.late = late
            b = B()
            print(b.greet(), B.via(b), b.explicit(), b.implicit(), len(calls))
            print(b.count(), B.via_count(b), B.from_class() is A.greet)
            for thunk in (A.lonely, A.star):
                try:
                    thunk()
                except RuntimeError as e:
                    print("RuntimeError", e)
            C = outer(3)
            print(C.scaled(2), C().run(5))


        main()
        """
    )
    expected = (
        "B>A.greet A.greet late:B late:B 1\n"
        "42 141 True\n"
        "RuntimeError super(): no arguments\n"
        "RuntimeError super(): no arguments\n"
        "7 15\n"
    )
    assert _cpython_output(source) == expected
    _run_on_five_collectors(tmp_path, "super_runtime", source, expected)


def test_super_unpacked_arguments_use_the_parent_signature(
    tmp_path, monkeypatch, pcc_runtime_archive,
):
    """Cython passes partial options from TempitaUtilityCode to UtilityCode."""
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source = textwrap.dedent(
        """
        calls = []
        default = []

        def options(data):
            calls.append("options")
            return data

        class Utility:
            def __init__(self, proto=None, impl=None, init=None, cleanup=None,
                         requires=default, name=None, file=None):
                self.values = (proto, impl, init, cleanup, requires is default, name, file)

            def total(self, x, y=10, *, bias=2) -> int:
                return x + y + bias

        class Template(Utility):
            def __init__(self, name=None, proto=None, impl=None, init=None,
                         file=None, **kwargs):
                super().__init__(proto, impl, init=init, name=name, file=file, **kwargs)

            def invoke(self, args, keywords) -> int:
                return super().total(*args, **options(keywords)) + 1

        class Collector:
            def collect(self, value, *rest, suffix=3, **extra):
                return value, rest, suffix, extra

        class Child(Collector):
            def probe(self, value):
                return super().collect(*(value, 5, 6), **{"suffix": 4, "marker": 7})

        print(Child().probe(8))
        t = Template(name="section", proto="header", file="lib.c")
        print(t.values)
        print(Template(cleanup="done", requires=[]).values)
        print(t.invoke((3,), {}), t.invoke((1, 2), {"bias": 4}))
        for bad in ({"x": 1}, {"unknown": 2}):
            try:
                t.invoke((7,), bad)
            except TypeError as error:
                print(type(error).__name__)
        print(len(calls))
        """
    )
    expected = _cpython_output(source)
    _run_on_five_collectors(tmp_path, "super_unpack", source, expected)
