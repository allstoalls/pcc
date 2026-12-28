"""typing's Generic, Protocol and TypeVar are run-time objects.

CPython: ``T = TypeVar("T")`` binds a type variable; ``class Box(Generic[T])``
puts typing.Generic in ``Box.__mro__`` (the alias's ``__mro_entries__``,
Language Reference 3.3.3.1), records ``Box.__orig_bases__`` and gives
``Box.__parameters__ == (T,)``; ``Box[int]`` is an alias whose
``__origin__`` is Box, and subscripting a class without type parameters
(``IntBox[str]``) raises TypeError. Generic[...] contributes no base when a
later base is a typing alias or the bases name Protocol.

pcc resolved typing imports at compile time and dropped Generic and
Protocol from the bases, so classes had neither in their MRO, no
``__parameters__`` and accepted any subscript; ``T = TypeVar("T")`` bound
nothing. The values now come from the owned ``_typing`` module
(pcc/stdlib/_typing.py), which the runtime imports on first use.

A typing import binds nothing at run time. One that also names a form of
typing (``from typing import Callable, TypeVar``) used to plan a CPython
module global per name, which stayed NULL in a native program, and
``TypeVar(...)`` called it.
"""
import os
import re
import subprocess
import sys
import textwrap

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.pipeline_import_scan import (
    _iter_source_import_specs,
    _source_uses_typing_runtime,
)
from pcc.frontends.python.py_lift import parse_and_lift


PROGRAM = textwrap.dedent(
    """
    from typing import Generic, Protocol, TypeVar

    T = TypeVar("T"); K = TypeVar("K"); U = TypeVar("U"); D = TypeVar("D", default=int)


    def attempt(f):
        try:
            return f()
        except Exception as e:
            return type(e).__name__ + ": " + str(e)


    class Box(Generic[T]):
        def __init__(self, item=None):
            self.item = item


    class IntBox(Box[int]):
        pass


    class Keyed(Box[T], Generic[K, T]):
        pass


    class Named(Keyed[str, int]):
        pass


    class Pair(Generic[T, U]):
        pass


    class WD(Generic[T, D]):
        pass


    class Reader(Protocol[T]):
        def read(self): ...


    class Counter(Reader[int]):
        pass


    class Bare(Protocol):
        pass


    class LG(list, Generic[T]):
        pass


    print([c.__name__ for c in Box.__mro__], Box.__parameters__, Box.__orig_bases__)
    print([c.__name__ for c in IntBox.__mro__], IntBox.__parameters__, IntBox.__orig_bases__)
    print([c.__name__ for c in Keyed.__bases__], Keyed.__parameters__, Keyed.__orig_bases__)
    print([c.__name__ for c in Named.__mro__], Named.__parameters__)
    print([c.__name__ for c in Counter.__mro__], Reader.__parameters__, Counter.__parameters__, Reader._is_protocol, Counter._is_protocol)
    print([c.__name__ for c in Bare.__mro__], Bare._is_protocol, [c.__name__ for c in LG.__bases__], LG.__parameters__)
    a = Box[int]
    print(a, a.__origin__ is Box, a.__args__, a.__parameters__, a is Box[int], a == Box[int], hash(a) == hash(Box[int]))
    print(Box[T], Box[T].__parameters__, Pair[int, T][str], Pair[T, U][int, str].__args__, Box[None], Box["Node"])
    partial = Pair[int, T]
    complete = partial[str]
    print(complete is Pair[int, T][str], complete is Pair[int, str], complete is partial[str,],
          complete().__orig_class__ is complete)
    mutable = [str]
    print(partial[mutable] is partial[mutable], partial[mutable].__args__[1] is mutable)
    print(WD[str], WD[str].__args__, a.__name__, a.__module__)
    b = Box[str]("x")
    print(type(b).__name__, b.item, b.__orig_class__)
    print(attempt(lambda: IntBox[str]))
    print(attempt(lambda: Box[int, str]))
    print(attempt(lambda: Pair[int]))
    print(attempt(lambda: Pair[int, str][float]))
    print(attempt(lambda: Generic[int]))
    print(attempt(lambda: Generic[T, T]))
    print(attempt(lambda: Generic[()]))
    print(attempt(lambda: Generic[T][int]))
    print(attempt(lambda: isinstance(b, Box[str])))
    print(attempt(lambda: issubclass(Box, Box[int])))


    class Even:
        def __instancecheck__(self, obj):
            return isinstance(obj, int) and obj % 2 == 0

        def __subclasscheck__(self, cls):
            return cls is bool


    print(isinstance(4, Even()), isinstance(3, Even()), issubclass(bool, Even()), issubclass(int, Even()))
    print(issubclass(Box, Generic), isinstance(b, Generic), Generic.__module__, Generic.__qualname__, Protocol.__module__)
    print(attempt(lambda: type("Plain", (Generic,), {})))
    print(T.__name__, T.__bound__, T.__constraints__, T.__covariant__, T.__default__, T.has_default(), D.has_default())
    print(TypeVar("S", int, str).__constraints__, TypeVar("B", bound="Node").__bound__)
    print(list[T].__parameters__, dict[T, list[U]].__parameters__, list[int].__parameters__)
    print(list[T][int], dict[T, list[U]][str, float], Box[list[T]].__parameters__, Box[list[T]][int])
    print(attempt(lambda: list[int][str]), attempt(lambda: list[T][int, str]), attempt(lambda: dict[T, U][int]))
    """
).lstrip()
OUTPUT = (
    "['Box', 'Generic', 'object'] (~T,) (typing.Generic[~T],)\n"
    "['IntBox', 'Box', 'Generic', 'object'] () (__main__.Box[int],)\n"
    "['Box', 'Generic'] (~K, ~T) (__main__.Box[~T], typing.Generic[~K, ~T])\n"
    "['Named', 'Keyed', 'Box', 'Generic', 'object'] ()\n"
    "['Counter', 'Reader', 'Protocol', 'Generic', 'object'] (~T,) () True False\n"
    "['Bare', 'Protocol', 'Generic', 'object'] True ['list', 'Generic'] (~T,)\n"
    "__main__.Box[int] True (<class 'int'>,) () True True True\n"
    "__main__.Box[~T] (~T,) __main__.Pair[int, str] (<class 'int'>, <class 'str'>) __main__.Box[NoneType] __main__.Box[ForwardRef('Node')]\n"
    "True False False True\n"
    "False True\n"
    "__main__.WD[str, int] (<class 'str'>, <class 'int'>) Box __main__\n"
    'Box x __main__.Box[str]\n'
    "TypeError: <class '__main__.IntBox'> is not a generic class\n"
    "TypeError: Too many arguments for <class '__main__.Box'>; actual 2, expected 1\n"
    "TypeError: Too few arguments for <class '__main__.Pair'>; actual 1, expected at least 2\n"
    'TypeError: __main__.Pair[int, str] is not a generic class\n'
    'TypeError: Parameters to Generic[...] must all be type variables or parameter specification variables.\n'
    'TypeError: Parameters to Generic[...] must all be unique\n'
    'TypeError: Parameter list to Generic[...] cannot be empty\n'
    'TypeError: Cannot subscript already-subscripted typing.Generic[~T]\n'
    'TypeError: Subscripted generics cannot be used with class and instance checks\n'
    'TypeError: Subscripted generics cannot be used with class and instance checks\n'
    'True False True False\n'
    'True True typing Generic typing\n'
    'TypeError: Cannot inherit from plain Generic\n'
    'T None () False typing.NoDefault False True\n'
    "(<class 'int'>, <class 'str'>) ForwardRef('Node')\n"
    '(~T,) (~T, ~U) ()\n'
    'list[int] dict[str, list[float]] (~T,) __main__.Box[list[int]]\n'
    'TypeError: list[int] is not a generic class TypeError: Too many arguments for list[~T]; '
    'actual 2, expected 1 TypeError: Too few arguments for dict[~T, ~U]; actual 1, expected at least 2\n'
)


COMBINED = textwrap.dedent(
    """
    from typing import Callable, Generic, TypeVar
    T = TypeVar("T")
    F = TypeVar("F", bound=Callable)
    try:
        from typing import Any, Protocol
    except ImportError:
        pass


    class Box(Generic[F]):
        def __init__(self, f):
            self.f = f


    class Reader(Protocol[T]):
        def read(self) -> Any: ...


    def apply(f: F) -> F:
        return f


    print(T, Box(len).f is len, apply(len) is len, [c.__name__ for c in Reader.__mro__])
    """
).lstrip()
COMBINED_OUTPUT = "~T True True ['Reader', 'Protocol', 'Generic', 'object']\n"

PACKAGE = {
    "tv.py": textwrap.dedent(
        """
        from typing import Generic, TypeVar

        T = TypeVar("T")


        class Base(Generic[T]):
            def get(self):
                return 1
        """
    ).lstrip(),
    "main.py": textwrap.dedent(
        """
        from typing import Generic
        from tv import T, Base


        class Box(Generic[T]):
            pass


        class Sub(Base[int]):
            pass


        print(T, Box.__parameters__, Box[int], Sub.__orig_bases__, Sub().get(), [c.__name__ for c in Sub.__mro__])
        """
    ).lstrip(),
}
PACKAGE_OUTPUT = "~T (~T,) __main__.Box[int] (tv.Base[int],) 1 ['Sub', 'Base', 'Generic', 'object']\n"


def _codegen(source):
    module = type_infer.infer_module(parse_and_lift(source, "typing_runtime.py", "typing_runtime"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    return str(codegen.generate(module))


def test_typing_runtime_names_admit_the_owned_module():
    assert _source_uses_typing_runtime("from typing import Generic\nclass A(Generic[T]): pass\n")
    assert _source_uses_typing_runtime("import typing\nT = typing.TypeVar('T')\n")
    assert _source_uses_typing_runtime("from typing import Protocol\n")
    assert not _source_uses_typing_runtime("from typing import Optional\nMyGeneric = 1\n")
    assert not _source_uses_typing_runtime("class Protocol:\n    pass\n")
    specs = _iter_source_import_specs(
        "from typing import TypeVar\nT = TypeVar('T')\n", top_level_only=True,
    )
    assert "_typing" in specs


def _calls(text, function):
    return re.findall(r"call [^\n]*@" + function + r"\(([^\n]*)", text)


def test_generic_bases_lower_to_typing_classes():
    text = _codegen(
        "from typing import Generic, Protocol, TypeVar\n"
        "T = TypeVar('T')\n"
        "class Box(Generic[T]):\n    pass\n"
        "class Reader(Protocol[T]):\n    pass\n"
        "class Both(Protocol, Generic[T]):\n    pass\n"
    )
    # Generic and Protocol are bases of the class objects, the hook runs for
    # each class, and each class with a subscripted base records them.
    assert len(_calls(text, "py_typing_base")) == 3
    assert len(_calls(text, "py_class_init_subclass")) == 3
    for name in ("Box", "Reader", "Both"):
        assert "@.classattr.typing_runtime." + name + ".__orig_bases__ = " in text
    # T is a run-time TypeVar.
    assert len(_calls(text, "py_typing_attr")) >= 1


def test_generic_alias_before_a_typing_alias_contributes_no_base():
    text = _codegen(
        "from typing import Generic, TypeVar\n"
        "T = TypeVar('T')\nK = TypeVar('K')\n"
        "class Box(Generic[T]):\n    pass\n"
        "class Keyed(Generic[K], Box[T]):\n    pass\n"
    )
    # Box's own base, but not Keyed's: Generic[K].__mro_entries__ returns ()
    # because the later Box[T] is a typing alias.
    assert len(_calls(text, "py_typing_base")) == 1


@pytest.mark.parametrize("imports", [
    "from typing import Callable, TypeVar\n",
    "try:\n    from typing import Callable, TypeVar\nexcept ImportError:\n    pass\n",
    "if True:\n    from typing import Callable, TypeVar\n",
])
def test_typing_import_with_a_compile_time_form_plans_no_cpython_global(imports):
    text = _codegen(imports + "T = TypeVar('T')\n")
    # Neither Callable nor TypeVar is a CPython module global; T is
    # typing's run-time TypeVar.
    assert ".cpy.modref." not in text
    assert len(_calls(text, "py_typing_attr")) >= 1


def test_generic_resubscription_caches_successes_by_raw_arguments(monkeypatch):
    from pcc.stdlib import _typing as provider

    monkeypatch.setattr(provider, "_specializations", {})
    t = provider.TypeVar("T")

    class Box(provider.Generic[t]):
        pass

    template = Box[t]
    specialize = provider._GenericAlias._specialize
    calls = []

    def tracked(alias, argument):
        calls.append(argument)
        return specialize(alias, argument)

    monkeypatch.setattr(provider._GenericAlias, "_specialize", tracked)
    first = template[str]
    assert first is Box[t][str] and first is not Box[str]
    assert first is not template[str,] and template[str,] is template[str,]
    assert first().__orig_class__ is first
    assert calls == [str, (str,)]
    mutable = [int]
    assert template[mutable] is not template[mutable]
    assert calls[2:] == [mutable, mutable]
    for _ in range(2):
        with pytest.raises(TypeError, match="Too many"):
            template[str, int]
    assert calls[4:] == [(str, int), (str, int)]
    with pytest.raises(TypeError, match="Too many") as raised:
        template[mutable, str]
    assert raised.value.__context__ is None


def test_generic_resubscription_retires_the_least_recently_used_entry(monkeypatch):
    from pcc.stdlib import _typing as provider

    monkeypatch.setattr(provider, "_specializations", {})
    t = provider.TypeVar("T")

    class Box(provider.Generic[t]):
        pass

    template = Box[t]
    kept = template[str]
    oldest = template[int]
    for i in range(126):
        template[type("Argument" + str(i), (), {})]
    assert template[str] is kept
    template[bytes]
    assert len(provider._specializations) == 128
    assert template[str] is kept and template[int] is not oldest


def test_reference_output(tmp_path):
    result = subprocess.run([sys.executable, "-c", PROGRAM], capture_output=True, text=True, timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, OUTPUT, "")
    result = subprocess.run([sys.executable, "-c", COMBINED], capture_output=True, text=True, timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, COMBINED_OUTPUT, "")
    result = subprocess.run([sys.executable, str(_write_package(tmp_path))], capture_output=True,
                            text=True, timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, PACKAGE_OUTPUT, "")


def _write_package(tmp_path):
    for name, text in PACKAGE.items():
        (tmp_path / name).write_text(text)
    return tmp_path / "main.py"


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
    source = tmp_path / "typing_generic.py"
    source.write_text(PROGRAM)
    assert _run_native(source, pcc_runtime_archive) == (0, OUTPUT, "")


@pytest.mark.integration
def test_native_combined_imports_match_cpython(tmp_path, pcc_runtime_archive):
    source = tmp_path / "typing_combined.py"
    source.write_text(COMBINED)
    assert _run_native(source, pcc_runtime_archive) == (0, COMBINED_OUTPUT, "")


@pytest.mark.integration
def test_native_package_matches_cpython(tmp_path, pcc_runtime_archive):
    assert _run_native(_write_package(tmp_path), pcc_runtime_archive) == (0, PACKAGE_OUTPUT, "")
