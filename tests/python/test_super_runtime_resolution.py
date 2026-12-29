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


def test_single_star_super_call_iterates_after_the_keyword_merge(tmp_path, monkeypatch, pcc_runtime_archive):
    """Match CALL_FUNCTION_EX when conversion or the mapping can run user code."""
    from tests.integration.pcc_native_e2e import compile_run_assert_no_libpython

    source = textwrap.dedent(
        """\
        class Arguments:
            def __iter__(self):
                print("iterate")
                return iter((7,))

        class Keywords:
            def keys(self):
                print("keys")
                return ["extra"]
            def __getitem__(self, key):
                print("lookup", key)
                return 3

        class BadKeywords:
            def keys(self):
                print("rejected")
                raise RuntimeError("bad mapping")

        class BadArguments:
            def __iter__(self):
                print("invalid")
                raise ValueError("bad iterable")

        class Base:
            def value(self, x, y=2, *, extra=0) -> int:
                return x + y + extra

        class Child(Base):
            def relay(self, args, kwargs) -> int:
                return super().value(*args, **kwargs) + 1

        def explicit(cls, obj, args, kwargs):
            return super(cls, obj).value(*args, **kwargs)

        obj = Child()
        print(obj.relay(Arguments(), Keywords()))
        print(explicit(Child, obj, Arguments(), Keywords()))
        try:
            obj.relay(Arguments(), BadKeywords())
        except RuntimeError as exc:
            print(str(exc))
        try:
            explicit(Child, obj, BadArguments(), Keywords())
        except ValueError as exc:
            print(str(exc))
        print(obj.relay((8,), {"extra": 1}))
        """
    )
    expected = _cpython_output(source)
    assert expected == (
        "keys\nlookup extra\niterate\n13\nkeys\nlookup extra\niterate\n12\n"
        "rejected\nbad mapping\nkeys\nlookup extra\ninvalid\nbad iterable\n12\n"
    )
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    compile_run_assert_no_libpython(
        "pcc0", tmp_path, driver_src=source, expected_stdout=expected.rstrip("\n"),
        compile_site="", label="super unpack order",
    )


def test_super_calls_bind_defaults_and_keywords_like_the_parent(
    tmp_path,
    monkeypatch,
    pcc_runtime_archive,
):
    # A default is evaluated once, where the parent's def statement ran: a
    # call through super() must not evaluate it again in the child's scope,
    # and a dataclass field default is a name of the parent's class body.
    # Keyword arguments run in source order, also ahead of ones that the
    # parent takes with ``**kwargs``, and a wrong argument count is a
    # TypeError when the call runs.
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))

    source = textwrap.dedent(
        """
        from dataclasses import dataclass, field

        LIMIT = 5


        def make(tag):
            print("make", tag)
            return [tag]


        def say(value):
            print("say", value)
            return value


        class Base:
            room = 7

            def __init__(self, x, shared=make("base"), top=LIMIT, own=room, neg=-1, rate=1.5):
                self.fields = (x, top, own, neg, rate)
                self.shared = shared

            def total(self, by: int = room) -> int:
                return by

            @staticmethod
            def pick(a, b=make("static")):
                return b

            @classmethod
            def build(cls, a, b=make("class")):
                return cls.__name__, b

            def order(self, a, b, c=3):
                return (a, b, c)

            def extras(self, a, *rest, key=make("key"), **more):
                return (a, rest, key, more)


        class Child(Base):
            def __init__(self):
                super().__init__(1)

            def total(self) -> int:
                return super().total() + super().total(by=2)

            def pick(self):
                return super().pick(1)

            @classmethod
            def build(cls):
                return super().build(1)

            def order(self):
                return super().order(b=say(2), a=say(1))

            def extras(self):
                return super().extras(1, 2, 3, z=4), super().extras(z=say("z"), a=say("a"))

            def wrong(self):
                return super().order(1, 2, 3, 4)

            def short(self):
                return super().order(1)


        @dataclass
        class Data:
            x: int
            top: int = LIMIT
            tags: tuple = ()
            pair: tuple = field(default=(1, 2), compare=False)
            items: list = field(default_factory=list)


        class DataChild(Data):
            def __init__(self, x):
                super().__init__(x)


        def attempt(tag, call):
            try:
                print(tag, call())
            except TypeError as error:
                print(tag, "TypeError")


        LIMIT = 6
        child = Child()
        attempt("fields", lambda: child.fields)
        attempt("shared", lambda: child.shared is Child().shared)
        attempt("total", child.total)
        attempt("pick", lambda: child.pick() is Base.pick(1))
        attempt("build", lambda: (Child.build()[0], Child.build()[1] is Base.build(1)[1]))
        attempt("order", child.order)
        attempt("extras", child.extras)
        attempt("wrong", child.wrong)
        attempt("short", child.short)
        attempt("data", lambda: vars(DataChild(1)))
        attempt("items", lambda: DataChild(1).items is DataChild(2).items)
        """
    )
    _run_on_five_collectors(tmp_path, "super_defaults", source, _cpython_output(source))


def test_super_calls_parent_functions_with_captures(tmp_path, monkeypatch, pcc_runtime_archive):
    """The class that a function made has its captures in the function object, also below staticmethod and classmethod."""
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source = textwrap.dedent(
        """
        def outer(n):
            class P:
                @staticmethod
                def scaled(x):
                    return x * n

                @classmethod
                def named(cls, x):
                    return cls.__name__, x + n

                def plain(self, x):
                    return type(self).__name__, x - n

            class C(P):
                def run(self, x):
                    return super().scaled(x), super().named(x), super().plain(x)

                @classmethod
                def of_class(cls, x):
                    return super().scaled(x), super().named(x), super().plain(cls(), x)

            class D(C):
                def run(self, x):
                    return super().run(x), super(C, self).named(x)

            return D


        D = outer(3)
        print(D().run(5), D.of_class(7))
        D.__mro__[2].scaled = lambda self, x: ("bound", x)
        print(D().run(5))
        """
    )
    _run_on_five_collectors(tmp_path, "super_captures", source, _cpython_output(source))
