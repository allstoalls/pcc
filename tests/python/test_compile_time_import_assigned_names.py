"""A typing or abc name that the module also assigns holds the imported value.

CPython: ``from typing import Protocol`` binds Protocol when it runs. A
fallback in an ``except ImportError`` handler (``Protocol = None``) runs only
when a statement of the try body raises, so after a successful import the
name is typing.Protocol, and a class over it has typing.Protocol in its MRO.

pcc resolves typing and abc imports at compile time, and the import
statement emitted nothing. A name the module also assigns is a module
global that only the assignment wrote, so it stayed NULL: ``class
Reader(Protocol)`` failed with "bases must be types", ``class Base(ABC)``
lost abc.ABC and its abstract methods no longer refused instantiation, and
reading the name returned the NULL global. The import now stores the
name's run-time value (typing's Generic, Protocol and TypeVar from the owned
_typing module, abc.ABC from the runtime) in that global; a handler that
runs still rebinds it.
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
from pcc.frontends.python.py_lift import parse_and_lift


PROGRAM = textwrap.dedent(
    """
    from typing import TypeVar
    try:
        from typing import Generic, Protocol
        from abc import ABC, abstractmethod
    except ImportError:
        Generic = Protocol = ABC = None

        def abstractmethod(f):
            return f

    try:
        from typing import TypeVar as TV
        raise ImportError("forced")
    except ImportError:
        TV = None

    T = TypeVar("T")


    class Reader(Protocol):
        def read(self) -> str:
            ...


    class Box(Generic[T]):
        pass


    class Base(ABC):
        @abstractmethod
        def run(self):
            ...


    class Impl(Base):
        def run(self):
            return "ran"


    def protocol_value():
        return Protocol


    print(Protocol, Protocol is protocol_value(), TV)
    print([c.__name__ for c in Reader.__mro__], [c.__name__ for c in Box.__mro__], Box[int])
    print(ABC, [c.__name__ for c in Base.__mro__])
    try:
        Base()
    except TypeError as exc:
        print("TypeError", "abstract" in str(exc))
    print(Impl().run())
    """
).lstrip()
OUTPUT = (
    "<class 'typing.Protocol'> True None\n"
    "['Reader', 'Protocol', 'Generic', 'object'] ['Box', 'Generic', 'object'] __main__.Box[int]\n"
    "<class 'abc.ABC'> ['Base', 'ABC', 'object']\n"
    "TypeError True\n"
    "ran\n"
)


METACLASS_PROGRAM = textwrap.dedent(
    """
    try:
        from abc import ABCMeta, abstractmethod
        from typing import TYPE_CHECKING
    except ImportError:
        ABCMeta = type
        TYPE_CHECKING = True


    class Shape(metaclass=ABCMeta):
        @abstractmethod
        def area(self):
            ...


    class Square(Shape):
        def area(self):
            return 4


    try:
        Shape()
    except TypeError as exc:
        print("TypeError", "abstract" in str(exc))
    print(TYPE_CHECKING, Square().area())
    print(type(Shape) is ABCMeta, type(Square) is ABCMeta)
    ABCMeta = type
    class Plain(metaclass=ABCMeta):
        pass
    print(type(Shape) is ABCMeta, type(Plain) is type, hasattr(Plain, "__abstractmethods__"))
    """
).lstrip()
METACLASS_OUTPUT = "TypeError True\nFalse 4\nTrue True\nFalse True False\n"


def _codegen(source):
    module = type_infer.infer_module(parse_and_lift(source, "assigned.py", "assigned"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    return str(codegen.generate(module))


def _global_stores(text, name):
    """Stores of a value (not module finalization's NULL) in the global."""
    return re.findall(r"call void \(ptr, ptr\) @pcc_gc_store_root\(ptr @\.modvar\.assigned\." + name
                      + r", ptr %", text)


def test_import_stores_the_value_of_a_name_the_module_also_assigns():
    text = _codegen(
        "try:\n    from typing import Protocol\n    from abc import ABC\n"
        "except ImportError:\n    Protocol = ABC = None\n"
        "class Reader(Protocol):\n    pass\n"
        "class Base(ABC):\n    pass\n"
    )
    # Each global is written by the import and by the handler.
    assert len(_global_stores(text, "Protocol")) == 2
    assert len(_global_stores(text, "ABC")) == 2
    assert re.search(r"call ptr \(ptr\) @py_typing_attr\(ptr getelementptr [^\n]*@\.pyattr\.Protocol,", text)
    assert re.search(r"call ptr \(\) @py_abc_class\(\)", text)


def _calls_of(text, function):
    return re.findall(r"= call [^\n]*@" + function + r"\(", text)


def _function_body(text, name):
    match = re.search(r"^define [^\n]*@" + name + r"\(.*?^}", text, re.S | re.M)
    assert match, name
    return match.group(0)


def test_reads_and_subscripted_bases_of_an_assigned_name_use_the_global():
    text = _codegen(
        "from typing import TypeVar\n"
        "try:\n    from typing import Generic, Protocol\n"
        "except ImportError:\n    Generic = Protocol = None\n"
        "T = TypeVar('T')\n"
        "class Box(Generic[T]):\n    pass\n"
        "class Reader(Protocol[T]):\n    pass\n"
        "def protocol_value():\n    return Protocol\n"
    )
    # A function reads the module global, which a handler that ran rebinds,
    # not typing's object.
    body = _function_body(text, "user_assigned_protocol_value")
    assert "@py_typing_attr(" not in body
    assert "load ptr, ptr @.modvar.assigned.Protocol" in body
    # Generic[T] and Protocol[T] are resolved to the classes the names hold,
    # whose metaclass makes the class; the classes record __orig_bases__ for
    # typing's __init_subclass__.
    assert len(_calls_of(text, "py_class_resolve_bases")) == 2
    assert len(_calls_of(text, "py_metaclass_call")) == 2
    assert not _calls_of(text, "py_typing_base")
    for name in ("Box", "Reader"):
        assert "@.classattr.assigned." + name + ".__orig_bases__ = " in text


def test_import_of_a_name_the_module_never_assigns_binds_no_global():
    text = _codegen("from typing import Protocol\nfrom abc import ABC\nclass Reader(Protocol, ABC):\n    pass\n")
    # The names stay compile-time markers that lower to their values.
    assert "@.modvar.assigned.Protocol" not in text
    assert "@.modvar.assigned.ABC" not in text


def test_name_without_a_compile_time_value_is_read_from_the_module():
    text = _codegen(
        "try:\n    from typing import Callable, TYPE_CHECKING\n"
        "except ImportError:\n    Callable = None\n    TYPE_CHECKING = True\n"
        "print(Callable, TYPE_CHECKING)\n"
    )
    # The code generator alone has no value for typing.Callable: the import
    # leaves the global unbound and the read, which asks the module, raises
    # NameError. TYPE_CHECKING is stored (False) and read without a check.
    assert len(_calls_of(text, "py_module_attr_get_site_indexed")) == 1
    assert re.search(r"@py_import_error_name\(ptr @\.name\.dynamic\.attr", text)
    assert "TYPE_CHECKING.missing" not in text
    assert len(_global_stores(text, "TYPE_CHECKING")) == 2


@pytest.mark.parametrize("program, output", [(PROGRAM, OUTPUT), (METACLASS_PROGRAM, METACLASS_OUTPUT)])
def test_reference_output(program, output):
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, output, "")


@pytest.mark.integration
@pytest.mark.parametrize("program, output", [(PROGRAM, OUTPUT), (METACLASS_PROGRAM, METACLASS_OUTPUT)])
def test_native_program_matches_cpython(tmp_path, pcc_runtime_archive, program, output):
    source = tmp_path / "assigned.py"
    source.write_text(program)
    binary = source.with_suffix("")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/usr/bin/false", PCC_HOST_PCC="/usr/bin/false")
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(binary)], env=environment, capture_output=True, text=True, timeout=20)
    assert (result.returncode, result.stdout, result.stderr) == (0, output, "")
