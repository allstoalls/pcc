"""Values typed by a typing.Protocol class are structural, not instances of it.

PEP 544 (https://peps.python.org/pep-0544/): a protocol class describes the
members a value must have; any class with those members satisfies it without
deriving from it. A parameter, return value or container element annotated
with a protocol therefore holds objects of unrelated classes. Treating the
annotation as the receiver's class dispatched ``s.speak()`` to the protocol's
own ``...`` body (returning None) and read protocol attributes through a slot
the real object does not have. Such receivers dispatch on the object, as
CPython does; an explicit subclass of the protocol is an ordinary nominal
class and inherits its default methods.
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
    from typing import Protocol


    class Speaker(Protocol):
        name: str

        def speak(self) -> str: ...

        def greet(self) -> str:
            return "hi " + self.speak()


    class Dog:
        def __init__(self):
            self.name = "rex"

        def speak(self) -> str:
            return "woof"


    class Cat(Speaker):
        def __init__(self):
            self.name = "tom"

        def speak(self) -> str:
            return "meow"


    def talk(s: Speaker) -> str:
        return s.name + ":" + s.speak()


    def pick(flag: bool) -> Speaker:
        if flag:
            return Dog()
        return Cat()


    REGISTRY: dict[str, Speaker] = {"dog": Dog(), "cat": Cat()}


    def cat_greeting(c: Cat) -> str:
        return c.greet()


    print(talk(Dog()), talk(Cat()), pick(True).speak(), pick(False).speak())
    print(REGISTRY["dog"].speak(), REGISTRY["cat"].speak(), cat_greeting(Cat()))
    """
).lstrip()
OUTPUT = "rex:woof tom:meow woof meow\nwoof meow hi meow\n"

# The protocol, a function typed by it and the structural implementation live
# in different modules; the importer's view of the signature is structural too.
PACKAGE = {
    "shapes.py": textwrap.dedent(
        """
        import typing


        class Sized(typing.Protocol):
            def size(self) -> int: ...


        def double(s: Sized) -> int:
            return s.size() * 2
        """
    ).lstrip(),
    "main.py": textwrap.dedent(
        """
        from shapes import Sized, double


        class Box:
            def size(self) -> int:
                return 21


        def first(items: list[Sized]) -> Sized:
            return items[0]


        print(double(Box()), first([Box()]).size())
        """
    ).lstrip(),
}
PACKAGE_OUTPUT = "42 21\n"


def _function(text, symbol):
    match = re.search(r"define [^\n]*@" + symbol + r"\(.*?\n}\n", text, re.S)
    assert match is not None, symbol
    return match.group(0)


def _direct_calls(body, symbol):
    return re.findall(r"call [^\n]*@" + symbol + r"\(", body)


def test_protocol_receivers_do_not_call_the_protocol_body():
    module = type_infer.infer_module(parse_and_lift(PROGRAM, "protocols.py", "protocols"))
    text = str(L1CodeGen(module, ir_scaffold_mode="on").generate(module))
    for symbol in ("user_protocols_talk", "user_protocols_pick", "main"):
        assert _direct_calls(_function(text, symbol), "user_protocols_Speaker_speak") == []
    # An explicit subclass is nominal: its inherited default method is direct.
    assert _direct_calls(_function(text, "user_protocols_cat_greeting"), "user_protocols_Speaker_greet")


@pytest.mark.parametrize("condition", ["False", "TYPE_CHECKING"])
def test_function_satisfies_a_protocol_declared_under_if(condition):
    source = textwrap.dedent(f"""
        from __future__ import annotations
        from typing import TYPE_CHECKING

        if {condition}:
            from typing import Protocol

            class Pager(Protocol):
                def __call__(self, text: str) -> None: ...

        def show(text: str) -> None:
            print(text)

        def get_pager() -> Pager:
            return show
        """)
    module = type_infer.infer_module(parse_and_lift(source, "pagers.py", "pagers"))
    pager = [statement for statement in module.body if getattr(statement, "name", "") == "get_pager"]
    assert type(pager[0].return_ty).__name__ == "DynType"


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
    source = tmp_path / "protocols.py"
    source.write_text(PROGRAM)
    assert _run_native(source, pcc_runtime_archive) == (0, OUTPUT, "")


@pytest.mark.integration
def test_native_package_matches_cpython(tmp_path, pcc_runtime_archive):
    assert _run_native(_write_package(tmp_path), pcc_runtime_archive) == (0, PACKAGE_OUTPUT, "")
