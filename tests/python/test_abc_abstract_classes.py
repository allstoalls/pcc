"""Abstract base classes: abc.ABC, ABCMeta and @abstractmethod.

abc (https://docs.python.org/3.15/library/abc.html): a class whose metaclass
is ABCMeta, directly or by deriving from ABC, records in
``__abstractmethods__`` every name whose value, resolved on the new class, is
abstract: its own namespace entries marked by ``abstractmethod`` and each
abstract name of its bases that no later definition replaces. ``object.__new__``
refuses to instantiate a class while that set is non-empty, with CPython's
TypeError message. ``ABC`` is a real class in the MRO, so ``isinstance(x,
ABC)`` holds for every instance of a subclass. ``abstractmethod`` sets
``__isabstractmethod__`` on the function, which is how an abstract method
inherited from a plain class keeps a name abstract. Three-argument ``type()``
over a managed base runs ABCMeta.__new__ as well.

pcc used to drop the ABC base, read ``ABC`` as a value from an uninitialized
global (so ``isinstance(x, ABC)`` was False), never refused an abstract
class and gave every class with an abstract method a tuple-valued
``__abstractmethods__``.

abc never runs, so ``import abc`` links no provider module. It used to link
pcc/stdlib/abc.py, whose class globals no statement initializes: a program
that also wrote ``from abc import ABC`` and named ABC in a function created
``class L(ABC)`` from that NULL global and crashed, and ``isinstance(x,
abc.ABC)`` read it and was False. ``abc.ABC`` and ``typing.Generic`` inside a
lambda read the module slot ``import abc`` never fills and raised NameError.
"""
import os
import re
import subprocess
import sys
import textwrap

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.codegen.errors import L1CodegenError
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.py_lift import parse_and_lift


PROGRAM = textwrap.dedent(
    """
    import abc
    from abc import ABC, ABCMeta, abstractmethod


    class Shape(ABC):
        def __init__(self, scale=1):
            self.scale = scale

        @abstractmethod
        def area(self): ...

        @abstractmethod
        def perimeter(self): ...

        def describe(self):
            return "shape " + str(self.area() * self.scale)


    class Square(Shape):
        def area(self):
            return 4

        def perimeter(self):
            return 8


    class Half(Shape):
        def area(self):
            return 1


    class Meta(metaclass=ABCMeta):
        @abstractmethod
        def run(self): ...


    class Runner(Meta):
        def run(self):
            return "ran"


    class Plain:
        @abstractmethod
        def f(self):
            return "plain"


    class Mixin:
        @abstractmethod
        def area(self):
            return 0


    class Mixed(Mixin, Shape):
        def perimeter(self):
            return 2


    class ByAttribute(Shape):
        area = 3
        perimeter = 12


    class Sized(abc.ABC):
        @property
        @abstractmethod
        def size(self): ...

        @classmethod
        @abstractmethod
        def make(cls): ...


    class Box(Sized):
        @property
        def size(self):
            return 7

        @classmethod
        def make(cls):
            return cls()


    class Scaled(Square):
        def __init__(self):
            super().__init__(5)


    class Q(abc.ABC):
        pass


    def build(cls):
        try:
            return cls()
        except TypeError as exc:
            return str(exc)


    def local_abstract(flag):
        class Local(ABC):
            @abstractmethod
            def go(self): ...

        class Done(Local):
            def go(self):
                return flag

        return build(Local), Done().go()


    print(Square().area(), isinstance(Square(), Shape), isinstance(Square(), ABC), issubclass(Square, ABC))
    print(build(Shape))
    print(build(Half))
    print(build(Meta))
    print(build(Mixed))
    try:
        Shape()
    except TypeError as exc:
        print("static:", exc)
    try:
        object.__new__(Half)
    except TypeError as exc:
        print("object.__new__:", exc)
    print(Runner().run(), Plain().f(), type(Q()).__name__, ByAttribute().area, Scaled().describe())
    print(Box().size, type(Box.make()).__name__, build(Sized))
    print(sorted(Shape.__abstractmethods__), sorted(Half.__abstractmethods__), Square.__abstractmethods__ == frozenset())
    print(sorted(Mixed.__abstractmethods__), sorted(Sized.__abstractmethods__), ABC.__abstractmethods__ == frozenset())
    print([c.__name__ for c in Square.__mro__], hasattr(Plain, "__abstractmethods__"), Plain.f.__isabstractmethod__)
    print(isinstance(Runner(), Meta), isinstance(Plain(), ABC), isinstance(1, ABC), abc.ABC is ABC, ABC)
    print(local_abstract("done"))
    Dyn = type("Dyn", (Half,), {})
    Done = type("Done", (Half,), {"perimeter": lambda self: 9})
    print(build(Dyn), Done().perimeter(), sorted(Dyn.__abstractmethods__), sorted(Done.__abstractmethods__))
    Half.__abstractmethods__ = frozenset()
    print(type(Half()).__name__, type(Half).__name__, type(Square).__name__, type(Box).__name__)
    Plain.__abstractmethods__ = frozenset({"f"})
    print(build(Plain))
    for names in (frozenset({"π"}), frozenset({"文", "a"}), frozenset({"a\\x00b"}),
                  frozenset({1}), ("z", "a")):
        Plain.__abstractmethods__ = names
        print(repr(build(Plain)))
    Plain.__abstractmethods__ = frozenset()
    print(Plain().f())
    """
).lstrip()
OUTPUT = (
    "4 True True True\n"
    "Can't instantiate abstract class Shape without an implementation for abstract methods 'area', 'perimeter'\n"
    "Can't instantiate abstract class Half without an implementation for abstract method 'perimeter'\n"
    "Can't instantiate abstract class Meta without an implementation for abstract method 'run'\n"
    "Can't instantiate abstract class Mixed without an implementation for abstract method 'area'\n"
    "static: Can't instantiate abstract class Shape without an implementation for abstract methods"
    " 'area', 'perimeter'\n"
    "object.__new__: Can't instantiate abstract class Half without an implementation for abstract"
    " method 'perimeter'\n"
    "ran plain Q 3 shape 20\n"
    "7 Box Can't instantiate abstract class Sized without an implementation for abstract methods"
    " 'make', 'size'\n"
    "['area', 'perimeter'] ['perimeter'] True\n"
    "['area'] ['make', 'size'] True\n"
    "['Square', 'Shape', 'ABC', 'object'] False True\n"
    "True False False True <class 'abc.ABC'>\n"
    "(\"Can't instantiate abstract class Local without an implementation for abstract method 'go'\", 'done')\n"
    "Can't instantiate abstract class Dyn without an implementation for abstract method 'perimeter' 9"
    " ['perimeter'] []\n"
    "Half ABCMeta ABCMeta ABCMeta\n"
    "Can't instantiate abstract class Plain without an implementation for abstract method 'f'\n"
    "\"Can't instantiate abstract class Plain without an implementation for abstract method 'π'\"\n"
    "\"Can't instantiate abstract class Plain without an implementation for abstract methods 'a', '文'\"\n"
    "\"Can't instantiate abstract class Plain without an implementation for abstract method 'a\\x00b'\"\n"
    "'sequence item 0: expected str instance, int found'\n"
    "\"Can't instantiate abstract class Plain without an implementation for abstract methods 'a', 'z'\"\n"
    "plain\n"
)

# The abstract class, a partial implementation and the instantiation live in
# different modules: the abstract set is computed from the bases' run-time
# classes, not from the importer's view of them.
PACKAGE = {
    "shapes.py": textwrap.dedent(
        """
        import abc


        class Shape(abc.ABC):
            @abc.abstractmethod
            def area(self): ...

            @abc.abstractmethod
            def name(self): ...
        """
    ).lstrip(),
    "partial.py": textwrap.dedent(
        """
        from shapes import Shape


        class Partial(Shape):
            def area(self):
                return 6


        class Full(Partial):
            def name(self):
                return "full"
        """
    ).lstrip(),
    "main.py": textwrap.dedent(
        """
        from shapes import Shape
        from partial import Full, Partial


        def build(cls):
            try:
                return cls()
            except TypeError as exc:
                return str(exc)


        full = Full()
        print(build(Partial))
        print(full.area(), full.name(), isinstance(full, Shape), sorted(Partial.__abstractmethods__))
        print([c.__name__ for c in Full.__mro__])
        """
    ).lstrip(),
}
PACKAGE_OUTPUT = (
    "Can't instantiate abstract class Partial without an implementation for abstract method 'name'\n"
    "6 full True ['name']\n"
    "['Full', 'Partial', 'Shape', 'ABC', 'object']\n"
)


def _generate(source):
    module = type_infer.infer_module(parse_and_lift(source, "abcs.py", "abcs"))
    return str(L1CodeGen(module, ir_scaffold_mode="on").generate(module))


def _calls(text, symbol):
    return re.findall(r"call [^\n]*@" + symbol + r"\(", text)


@pytest.mark.parametrize("header,base", [
    ("from abc import ABC\n", "ABC"),
    ("from abc import ABC as Base\n", "Base"),
    ("import abc\n", "abc.ABC"),
])
def test_abc_base_is_the_runtime_class(header, base):
    text = _generate(header + "\n\nclass A(" + base + "):\n    pass\n")
    assert _calls(text, "py_abc_class")
    assert len(_calls(text, "py_class_init_abc")) == 1


def test_abstract_methods_are_computed_at_run_time_not_declared():
    text = _generate("from abc import abstractmethod\n\n\nclass Plain:\n    @abstractmethod\n"
                     "    def f(self):\n        return 1\n")
    # The run-time hook marks the function; a plain class gets no
    # __abstractmethods__ attribute.
    assert len(_calls(text, "py_class_init_abc")) == 1
    assert "__abstractmethods__" not in text


@pytest.mark.parametrize("header,decorator,marks", [
    ("from abc import abstractmethod\n", "abstractmethod", True),
    ("import abc\n", "abc.abstractmethod", True),
    ("from elsewhere import abstractmethod\n", "abstractmethod", False),
    ("def abstractmethod(f):\n    return f\n", "abstractmethod", False),
    ("from abc import abstractmethod\nabstractmethod = print\n", "abstractmethod", False),
    ("import abc\ntry:\n    import abc\nexcept ImportError:\n    abc = None\n", "abc.abstractmethod", False),
    ("from abc import abstractproperty\n", "abstractproperty", False),
])
def test_the_import_says_whether_a_decorator_is_abstractmethod(header, decorator, marks):
    """class lowering marks abc's own; any other one is called."""
    module = parse_and_lift(header + "class A:\n    @" + decorator + "\n    def f(self): pass\n", "names.py", "names")
    body = module.body[-1].body
    assert [getattr(stmt, "name", None) for stmt in body] == (["f"] if marks else ["__pcc_decorated__f", None])


@pytest.mark.parametrize("header,metaclass", [
    ("from abc import ABCMeta\n", "ABCMeta"),
    ("import abc\n", "abc.ABCMeta"),
])
def test_abcmeta_metaclass_makes_the_class_managed(header, metaclass):
    text = _generate(header + "\n\nclass A(metaclass=" + metaclass + "):\n    pass\n")
    # The last argument says the metaclass itself is ABCMeta.
    assert len(re.findall(r"call [^\n]*@py_class_init_abc\([^\n]*, i64 1\)", text)) == 1


@pytest.mark.parametrize("source", [
    "from abc import ABCMeta\n\nprint(ABCMeta)\n",
    "import abc\n\nprint(abc.ABCMeta)\n",
])
def test_abcmeta_value_uses_the_runtime_metaclass(source):
    text = _generate(source)
    assert _calls(text, "py_abc_metaclass")
    assert not re.search(r"%exc\.NotImplementedError[.\d]* = call", text)


ABSTRACT_DECORATOR_AS_A_VALUE = textwrap.dedent("""\
    import abc
    from abc import ABC, abstractmethod

    def plain():
        return 1

    class Marked:
        pass

    mark = abstractmethod
    print(mark(plain) is plain, plain.__isabstractmethod__, abc.abstractmethod is mark, mark.__name__)
    saved = plain.__dict__
    plain.__dict__ = {}
    print(hasattr(plain, "__isabstractmethod__"), saved["__isabstractmethod__"])
    print(mark(funcobj=plain) is plain, plain.__dict__["__isabstractmethod__"])
    del plain.__isabstractmethod__
    print(hasattr(plain, "__isabstractmethod__"), mark(plain) is plain)

    class Setter:
        def __setattr__(self, name, value):
            print("setter", name, value)
            if fail:
                raise RuntimeError("setter failed")

    custom = Setter()
    for fail in (False, True):
        try:
            print(mark(custom) is custom)
        except RuntimeError as error:
            print(str(error))
    print(mark(Marked).__isabstractmethod__)
    try:
        mark(1)
    except AttributeError:
        print("refused")
    try:
        mark()
    except TypeError as error:
        print(error)

    class Shape(ABC):
        if plain():
            @abstractmethod
            def area(self):
                ...

            @property
            @mark
            def side(self):
                ...

        size = mark(lambda self: 0)

    print(sorted(Shape.__abstractmethods__))

    class Square(Shape):
        side = 2
        size = 3

        def area(self):
            return self.side * self.side

    print(Square().area())
""")


def test_abstract_decorator_is_a_value():
    text = _generate("from abc import abstractmethod\nprint(abstractmethod)\n")
    assert "@py_abc_member(" in text


@pytest.mark.integration
def test_native_abstract_decorator_as_a_value(tmp_path, pcc_runtime_archive):
    source = tmp_path / "abstract_value.py"
    source.write_text(ABSTRACT_DECORATOR_AS_A_VALUE)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True,
                              text=True, timeout=30, check=True)
    assert _run_native(source, pcc_runtime_archive) == (0, expected.stdout, "")


ABCMETA_ON_AN_UNTAKEN_BRANCH = textwrap.dedent("""
    import abc
    import sys

    # protobuf's descriptor.py binds its metaclass this way; the ABCMeta
    # branch serves only its pure-Python backend.
    if len(sys.argv) > 5:
        Meta = abc.ABCMeta
    else:
        Meta = None

    print("compiled", Meta)
    from abc import ABCMeta as Imported

    class Direct(metaclass=abc.ABCMeta):
        pass

    class Child(Direct):
        pass

    class Derived(abc.ABC):
        pass

    def read():
        return (lambda: abc.ABCMeta)()

    value = abc.ABCMeta
    print(value, value is Imported, read() is value, value is not type)
    print(value.__name__, value.__module__, issubclass(value, type))
    print(type(abc.ABC) is value, type(Direct) is value, type(Child) is value)
    print(isinstance(Derived, value), type(Derived) is value, isinstance(int, value))
    dynamic = value("D", (), {})
    print(type(dynamic) is value, len(dynamic.__abstractmethods__))
    print(type(type("E", (Direct,), {})) is value)
    print(value.__bases__ == (type,), type(value) is type)
""")


@pytest.mark.integration
def test_native_abcmeta_value_on_an_untaken_branch(tmp_path, pcc_runtime_archive):
    source = tmp_path / "abcmeta_branch.py"
    source.write_text(ABCMETA_ON_AN_UNTAKEN_BRANCH)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True,
                              text=True, timeout=30, check=True)
    assert _run_native(source, pcc_runtime_archive) == (0, expected.stdout, "")


ABC_OBSERVABLE = textwrap.dedent("""\
    import abc
    import gc

    class Observer:
        def __init_subclass__(cls):
            print(cls.__name__, type(cls) is abc.ABCMeta)

    Meta = abc.ABCMeta
    class Base(Observer, metaclass=Meta):
        @abc.abstractmethod
        def run(self):
            pass

    class Child(Base):
        def run(self):
            return 42

    dynamic = Meta("Dynamic", (Observer,), {"run": Base.run})
    derived = type("Derived", (Base,), {})
    gc.collect()
    for cls in (abc.ABC, Base, Child, dynamic, derived):
        print(type(cls) is Meta, type(cls.__abstractmethods__) is frozenset,
              sorted(cls.__abstractmethods__))
    print(Child().run())
    try:
        dynamic()
    except TypeError as error:
        print(str(error))
""")


@pytest.mark.integration
def test_native_abcmeta_is_visible_before_init_subclass(tmp_path, pcc_runtime_archive):
    source = tmp_path / "abc_observer.py"
    source.write_text(ABC_OBSERVABLE)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True,
                              text=True, timeout=30, check=True)
    assert _run_native(source, pcc_runtime_archive) == (0, expected.stdout, "")


BOTH_SPELLINGS_PROGRAM = textwrap.dedent("""\
    import abc
    import typing
    from abc import ABC
    import abc as m


    class K(abc.ABC):
        pass


    class L(ABC):
        pass


    def f(x):
        return isinstance(x, abc.ABC), isinstance(x, ABC)


    def g():
        return (lambda: abc.ABC)().__name__


    print("module", isinstance(K(), abc.ABC), isinstance(L(), abc.ABC), isinstance(K(), ABC))
    print("function", f(K()), f(L()), f(5))
    print("lambda", (lambda: abc.ABC.__name__)(), g(), (lambda: m.ABC is ABC)())
    print("typing", (lambda: typing.Generic.__name__)(), (lambda: typing.Protocol.__name__)())
    print("isinstance", (lambda: isinstance(K(), abc.ABC))(), (lambda: issubclass(L, m.ABC))())
    print("mro", [c.__name__ for c in L.__mro__], abc.ABC is ABC)
""")

BOTH_SPELLINGS_OUTPUT = """\
module True True True
function (True, True) (True, True) (False, False)
lambda ABC ABC True
typing Generic Protocol
isinstance True True
mro ['L', 'ABC', 'object'] True
"""


@pytest.mark.parametrize("statement,expression", [
    ("from abc import ABCMeta as Meta", "Meta"),
    ("from abc import ABC as Base", "Base"),
    ("import abc as lib", "lib.ABCMeta"),
])
def test_abc_function_import_binds_a_local(statement, expression):
    text = _generate(f"def read():\n    {statement}\n    return {expression}\n")
    assert _calls(text, "py_abc_module")
    assert not _calls(text, "py_compiled_module_import_by_name")
    assert not _calls(text, "py_cpy_import")


LOCAL_IMPORTS = textwrap.dedent("""\
    import abc
    import gc
    import sys

    def read(flag):
        if flag:
            from abc import ABCMeta as resolved
        else:
            from abc import ABC as resolved
        return resolved

    def local():
        import abc as lib
        from abc import ABCMeta
        saved = ABCMeta
        ABCMeta = type
        print(saved is lib.ABCMeta, ABCMeta is type)
        return lib

    def capture():
        import abc as mod
        return lambda: mod

    def global_value():
        return abc

    print(read(True) is abc.ABCMeta, read(False) is abc.ABC)
    result = local()
    get = capture()
    gc.collect()
    print(result.__name__, result is abc, global_value() is result)
    print(get() is result, sys.modules["abc"] is result)
""")


@pytest.mark.integration
def test_local_abc_imports_match_cpython(tmp_path, pcc_runtime_archive):
    source = tmp_path / "abc_local.py"
    source.write_text(LOCAL_IMPORTS)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True,
                              text=True, timeout=30, check=True)
    assert _run_native(source, pcc_runtime_archive) == (0, expected.stdout, "")


def test_import_abc_links_no_provider(tmp_path):
    from pcc.frontends.python.pipeline_dependency_closure import (
        _expand_required_native_builtin_providers,
    )
    source = tmp_path / "uses_abc.py"
    source.write_text("import abc\nimport typing\n\n\ndef f():\n    import abc\n")
    sources, modules = [str(source)], ["uses_abc"]
    _expand_required_native_builtin_providers(sources, modules, {"uses_abc": str(source)})
    # typing's provider stays: it brings _typing, where typing's values live.
    assert modules == ["uses_abc", "typing"]


def test_both_import_spellings_reference_output():
    result = subprocess.run([sys.executable, "-c", BOTH_SPELLINGS_PROGRAM], capture_output=True,
                            text=True, timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, BOTH_SPELLINGS_OUTPUT, "")


@pytest.mark.integration
def test_native_both_import_spellings_match_cpython(tmp_path, pcc_runtime_archive):
    source = tmp_path / "both_spellings.py"
    source.write_text(BOTH_SPELLINGS_PROGRAM)
    assert _run_native(source, pcc_runtime_archive) == (0, BOTH_SPELLINGS_OUTPUT, "")


def test_classes_that_cannot_be_abstract_skip_the_hook():
    text = _generate("class A:\n    pass\n\n\nclass E(ValueError):\n    pass\n\n\nclass S(str):\n    pass\n")
    assert _calls(text, "py_class_init_abc") == []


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
    source = tmp_path / "abcs.py"
    source.write_text(PROGRAM)
    assert _run_native(source, pcc_runtime_archive) == (0, OUTPUT, "")


@pytest.mark.integration
def test_native_package_matches_cpython(tmp_path, pcc_runtime_archive):
    assert _run_native(_write_package(tmp_path), pcc_runtime_archive) == (0, PACKAGE_OUTPUT, "")
