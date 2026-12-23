"""Module-level class statements whose bases are run-time values.

A class statement evaluates its base expressions when it runs
(https://docs.python.org/3/reference/compound_stmts.html#class-definitions).
A base named by a module-level assignment or given by a call has no
compile-time class, so its value, MRO entries and methods come from the
statement's execution, exactly as for a function-local class with a run-time
base (test_local_class_method_closures). Dropping such a base from the native
class silently removed every inherited attribute.
"""
import os
import re
import subprocess
import sys
import textwrap

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.codegen.class_gen import ClassLoweringError
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.pipeline_context import build_closed_world_context
from pcc.frontends.python.py_lift import parse_and_lift


PROGRAM = textwrap.dedent(
    """
    class A:
        def __init__(self, value=1):
            self.value = value

        def f(self):
            return self.value


    Alias = A


    class X(Alias):
        def g(self):
            return self.f() + 1


    def make(step):
        class Made:
            def h(self):
                return step * 10
        return Made


    class Y(make(3)):
        def total(self):
            return self.h() + 1


    class Z(X):
        def g(self):
            return super().g() * 100


    Alias = Y


    def local():
        class W(Alias):
            pass
        return W().total()


    class Known:
        def m(self):
            return "known"


    def runtime_base():
        class R:
            def m(self):
                return "runtime"
        return R


    class Mixed(runtime_base(), Known):
        pass


    x = X(5)
    print(x.f(), x.g(), isinstance(x, A), [c.__name__ for c in X.__mro__])
    y = Y()
    print(y.h(), y.total(), [c.__name__ for c in Y.__mro__])
    z = Z(2)
    print(z.g(), z.value, isinstance(z, A), [c.__name__ for c in Z.__mro__])
    print(local())
    print(Mixed().m(), [c.__name__ for c in Mixed.__mro__])
    """
).lstrip()
OUTPUT = (
    "5 6 True ['X', 'A', 'object']\n"
    "30 31 ['Y', 'Made', 'object']\n"
    "300 2 True ['Z', 'X', 'A', 'object']\n"
    "31\n"
    "runtime ['Mixed', 'R', 'Known', 'object']\n"
)

# A class with a run-time base in one module, subclassed and read through its
# instance attributes in another.
PACKAGE = {
    "a.py": textwrap.dedent(
        """
        class A:
            def __init__(self, value):
                self.value = value

            def f(self):
                return self.value


        def make():
            class Made(A):
                def f(self):
                    return super().f() + 100
            return Made


        class X(make()):
            def __init__(self, value):
                super().__init__(value)
                self.extra = value * 2
        """
    ).lstrip(),
    "b.py": textwrap.dedent(
        """
        from a import X


        class Z(X):
            def __init__(self):
                super().__init__(3)
                self.own = 4

            def total(self):
                return self.f() + self.extra + self.own


        def run():
            z = Z()
            x = X(1)
            print(z.total(), z.value, z.extra, z.own, x.extra, x.f(), [c.__name__ for c in Z.__mro__])
        """
    ).lstrip(),
    # The base's qualified name binds nothing in the module.
    "c.py": textwrap.dedent(
        """
        import a


        class C(a.X):
            pass
        """
    ).lstrip(),
    "main.py": textwrap.dedent(
        """
        import c
        from b import run

        run()
        print(sorted(name for name in vars(c) if not name.startswith("__")), c.C(5).extra)
        """
    ).lstrip(),
}
PACKAGE_OUTPUT = "113 3 6 4 2 101 ['Z', 'X', 'Made', 'A', 'object']\n['C', 'a'] 10\n"

# ``__slots__`` on classes with a run-time base, one of them an attribute of
# a module value: the slots follow the base's layout, and the instances have
# a ``__dict__`` only when the slots list one or a base gives them one.
SLOTS_PROGRAM = textwrap.dedent(
    """
    class A:
        __slots__ = ("value",)

        def __init__(self, value):
            self.value = value


    Alias = A


    class S(Alias):
        __slots__ = ("extra", "__secret")

        def __init__(self, value):
            super().__init__(value)
            self.extra = value * 2
            self.__secret = value + 1

        def secret(self):
            return self.__secret


    class D(Alias):
        __slots__ = ("extra", "__dict__")


    class P:
        pass


    Plain = P


    class Q(Plain):
        __slots__ = ("only",)


    class Holder:
        pass


    holder = Holder()
    holder.Base = A


    class H(holder.Base):
        __slots__ = ("tag",)

        def __init__(self, value):
            super().__init__(value)
            self.tag = "h"


    s = S(3)
    print(s.value, s.extra, s.secret())
    try:
        s.other = 1
    except AttributeError:
        print("S has no attribute other")
    try:
        vars(s)
    except TypeError:
        print("S has no __dict__")
    d = D(4)
    d.extra = 5
    d.other = 6
    print(d.value, d.extra, d.other, vars(d))
    q = Q()
    q.only = 7
    q.other = 8
    print(q.only, q.other, vars(q))
    h = H(9)
    print(h.value, h.tag, [c.__name__ for c in H.__mro__])
    """
).lstrip()
SLOTS_OUTPUT = (
    "3 6 4\n"
    "S has no attribute other\n"
    "S has no __dict__\n"
    "4 5 6 {'other': 6}\n"
    "7 8 {'other': 8}\n"
    "9 h ['H', 'A', 'object']\n"
)


def _runtime_layout_calls(source, constructor="py_class_new_runtime_layout"):
    module = type_infer.infer_module(parse_and_lift(source, "bases.py", "bases"))
    text = str(L1CodeGen(module, ir_scaffold_mode="on").generate(module))
    return len(re.findall(r"call [^\n]*@" + constructor + r"\(", text))


_PUBLISHED = """class Parent:
    def inherited(self):
        return 42

mapping = {"Published": Parent}
for key in mapping:
    globals()[key] = mapping[key]
"""
_CONSUMER = """from . import provider as types_here

class Child(types_here.Published):
    pass

print(Child.__bases__[0] is types_here.Parent, Child().inherited())
try:
    class Missing(types_here.NoSuchClass):
        pass
except AttributeError:
    print("missing")
"""


def _write_published_package(tmp_path):
    package = tmp_path / "records"
    package.mkdir()
    paths = []
    for filename, source in (("__init__.py", ""), ("provider.py", _PUBLISHED), ("consumer.py", _CONSUMER)):
        path = package / filename
        path.write_text(source)
        paths.append(str(path))
    main = tmp_path / "app.py"
    main.write_text("import records.consumer\n")
    return main, paths


def _published_base_codegen(tmp_path):
    _, paths = _write_published_package(tmp_path)
    modules, exports, derived = build_closed_world_context(
        paths, ["records", "records.provider", "records.consumer"],
    )
    assert "Published" not in exports["records.provider"]
    consumer = next(m for m in modules if m.name == "records.consumer")
    external = {name: value for name, value in exports.items() if name != consumer.name}
    typed = type_infer.infer_module(consumer, external_exports=external, derived_class_map=derived)
    codegen = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
    codegen._native_module_exports = exports
    codegen._program_module_names = set(exports)
    codegen._sibling_module_inits = tuple(external)
    return codegen, typed


def test_compiled_module_can_publish_a_base_through_globals(tmp_path):
    codegen, typed = _published_base_codegen(tmp_path)
    text = str(codegen.generate(typed))
    assert len(re.findall(r"call [^\n]*@py_class_new_runtime_layout\(", text)) == 2


def test_context_only_export_cannot_supply_a_runtime_base(tmp_path):
    codegen, typed = _published_base_codegen(tmp_path)
    codegen._program_module_names.remove("records.provider")
    codegen._sibling_module_inits = ("records",)
    with pytest.raises(ClassLoweringError, match="native class base is unavailable: records.provider.Published"):
        codegen.generate(typed)


@pytest.mark.integration
def test_published_base_preserves_identity_and_missing_lookup(tmp_path, pcc_runtime_archive):
    main, _ = _write_published_package(tmp_path)
    reference = subprocess.run([sys.executable, str(main)], capture_output=True, text=True, timeout=30)
    expected = (0, "True 42\nmissing\n", "")
    assert (reference.returncode, reference.stdout, reference.stderr) == expected
    assert _run_native(main, pcc_runtime_archive) == expected


@pytest.mark.parametrize("header,base", [
    ("class A:\n    pass\n\n\nAlias = A\n", "Alias"),
    ("def make():\n    class B:\n        pass\n    return B\n", "make()"),
    ("class A:\n    pass\n\n\nclass H:\n    pass\n\n\nh = H()\nh.Base = A\n", "h.Base"),
    ("class H:\n    class A:\n        pass\n", "H.A"),
    ("class A:\n    pass\n\n\ntable = {'a': A}\n", "table['a']"),
    ("class A:\n    pass\n\n\nflag = True\n", "A if flag else dict"),
    ("def make():\n    return list\n", "make()[int]"),
])
def test_run_time_base_builds_the_class_from_the_base_value(header, base):
    assert _runtime_layout_calls(header + "\n\nclass X(" + base + "):\n    pass\n") == 1


@pytest.mark.parametrize("body", [
    "def make(module):\n    class X(module.Base):\n        pass\n    return X\n",
    "def make(module):\n    class X(module.part.Base):\n        pass\n    return X\n",
    "class H:\n    def make(self):\n        class X(self.Base):\n            pass\n        return X\n",
])
def test_an_attribute_of_a_local_is_a_run_time_base(body):
    """``class X(module.Base)`` in a function lost its base."""
    assert _runtime_layout_calls(body) == 1


LOCAL_PROGRAM = """
import types


class Base:
    made = []

    def __init__(self, name, *rest, **options):
        self.name = name
        self.rest = rest
        self.options = options
        Base.made.append(name)

    def greet(self):
        return "hello " + self.name


holder = types.SimpleNamespace(Base=Base, part=types.SimpleNamespace(Base=Base))


def make(module, extra):
    class Protocol(module.Base):
        def __init__(s, *args, **kw):
            super().__init__(*args, **kw)
            s.extra = extra

        def greet(s):
            return super().greet() + "!" + str(s.extra)
    return Protocol


class Factory:
    kind = Base

    def make(self):
        class Plain(self.kind):
            pass

        class Deep(holder.part.Base, Plain if False else object):
            pass
        return Plain, Deep


def imported():
    import collections

    class Ordered(collections.OrderedDict):
        def __init__(self, *args):
            super().__init__(*args)
            self.count = len(self)
    return Ordered


Protocol = make(holder, 7)
p = Protocol("p", 1, 2, key="v")
print(p.greet(), p.rest, p.options, Protocol.__mro__[1] is Base, isinstance(p, Base))
Plain, Deep = Factory().make()
print(Plain("q").greet(), Deep("r").greet(), Plain.__bases__ == (Base,), Base.made)
o = imported()([("a", 1), ("b", 2)])
print(o.count, list(o.items()), type(o).__mro__[1].__name__)
try:
    make(types.SimpleNamespace(), 1)
except AttributeError as error:
    print("AttributeError", error)
"""


@pytest.mark.integration
def test_native_local_class_on_an_attribute_base_matches_cpython(tmp_path, pcc_runtime_archive):
    source = tmp_path / "local_bases.py"
    source.write_text(LOCAL_PROGRAM)
    reference = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert (reference.returncode, reference.stderr) == (0, "")
    assert _run_native(source, pcc_runtime_archive) == (0, reference.stdout, "")


def test_run_time_base_lays_out_the_declared_slots():
    """The class statement adds the slots to its bases' run-time layout."""
    source = "class A:\n    pass\n\n\nAlias = A\n\n\nclass X(Alias):\n    __slots__ = ('x',)\n"
    assert _runtime_layout_calls(source, "py_class_new_runtime_slots_layout") == 1
    assert _runtime_layout_calls(source) == 0


def test_static_class_and_builtin_bases_keep_the_compiled_layout():
    source = "class A:\n    pass\n\n\nclass X(A):\n    pass\n\n\nclass E(ValueError):\n    pass\n"
    assert _runtime_layout_calls(source) == 0


def _write_package(tmp_path):
    for name, text in PACKAGE.items():
        (tmp_path / name).write_text(text)
    return tmp_path / "main.py"


def test_reference_output(tmp_path):
    result = subprocess.run([sys.executable, "-c", PROGRAM], capture_output=True, text=True, timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, OUTPUT, "")
    result = subprocess.run([sys.executable, str(_write_package(tmp_path))], capture_output=True,
                            text=True, timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, PACKAGE_OUTPUT, "")
    result = subprocess.run([sys.executable, "-c", SLOTS_PROGRAM], capture_output=True, text=True, timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, SLOTS_OUTPUT, "")


def _run_native(source, pcc_runtime_archive):
    binary = source.with_suffix("")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/usr/bin/false", PCC_HOST_PCC="/usr/bin/false")
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(binary)], env=environment, capture_output=True, text=True, timeout=20)
    return result.returncode, result.stdout, result.stderr


@pytest.mark.integration
def test_native_program_matches_cpython(tmp_path, pcc_runtime_archive):
    source = tmp_path / "bases.py"
    source.write_text(PROGRAM)
    assert _run_native(source, pcc_runtime_archive) == (0, OUTPUT, "")


@pytest.mark.integration
def test_native_package_matches_cpython(tmp_path, pcc_runtime_archive):
    assert _run_native(_write_package(tmp_path), pcc_runtime_archive) == (0, PACKAGE_OUTPUT, "")


@pytest.mark.integration
def test_native_slots_on_run_time_bases_match_cpython(tmp_path, pcc_runtime_archive):
    source = tmp_path / "slots.py"
    source.write_text(SLOTS_PROGRAM)
    assert _run_native(source, pcc_runtime_archive) == (0, SLOTS_OUTPUT, "")
