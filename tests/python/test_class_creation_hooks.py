"""Class creation runs ``__init_subclass__``; subscripting a class runs ``__class_getitem__``.

Language Reference 3.3.3.2 ("Customizing class creation"): when a class is
created, ``type.__new__`` calls ``__init_subclass__`` on the parent of the
new class, after ``__set_name__`` and before the class decorators. 3.3.5.1
("Emulating generic types"): ``C[key]`` on a class whose metaclass has no
``__getitem__`` calls ``C.__class_getitem__(key)``. Both methods are
implicitly class methods when defined as plain functions; without
``__class_getitem__`` subscription raises "type 'C' is not subscriptable".

pcc never called ``__init_subclass__``, compiled both methods as instance
methods, and raised "'type' object is not subscriptable" for every user
class subscript.
"""
import os
import re
import subprocess
import sys
import textwrap

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.method_decorators import implicit_classmethod
from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.py_lift import parse_and_lift


PROGRAM = textwrap.dedent(
    """
    events = []


    def note(text):
        events.append(text)


    class Desc:
        def __set_name__(self, owner, name):
            note("set_name " + owner.__name__ + "." + name)


    class Base:
        registry = []

        def __init_subclass__(cls, **kwargs):
            super().__init_subclass__(**kwargs)
            note("init_subclass " + cls.__name__)
            Base.registry.append(cls.__name__)

        def __class_getitem__(cls, item):
            return (cls.__name__, item)


    def tag(cls):
        note("decorate " + cls.__name__)
        return cls


    @tag
    class Sub(Base):
        d = Desc()


    class Leaf(Sub):
        pass


    class Override(Base):
        def __init_subclass__(cls):
            note("override " + cls.__name__)


    class Child(Override):
        pass


    class Strict:
        def __init_subclass__(cls):
            if cls.__name__.startswith("Bad"):
                raise TypeError("refused " + cls.__name__)


    class Plain:
        pass


    def main():
        try:
            class BadChild(Strict):
                pass
            note("not refused")
        except TypeError as error:
            note(str(error))

        class Local(Base):
            pass

        print(events)
        print(Base.registry)
        print(Base[int], Leaf[str], Override["x"], Base.__class_getitem__(float))
        print(type(Base.__dict__["__init_subclass__"]).__name__, type(Base.__dict__["__class_getitem__"]).__name__)
        try:
            Plain[int]
        except TypeError as error:
            print(error)


    main()
    """
).lstrip()
OUTPUT = (
    "['set_name Sub.d', 'init_subclass Sub', 'decorate Sub', 'init_subclass Leaf', "
    "'init_subclass Override', 'override Child', 'refused BadChild', 'init_subclass Local']\n"
    "['Sub', 'Leaf', 'Override', 'Local']\n"
    "('Base', <class 'int'>) ('Leaf', <class 'str'>) ('Override', 'x') ('Base', <class 'float'>)\n"
    "classmethod classmethod\n"
    "type 'Plain' is not subscriptable\n"
)


def _codegen(source):
    module = type_infer.infer_module(parse_and_lift(source, "class_hooks.py", "class_hooks"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    text = str(codegen.generate(module))
    return codegen, text


def test_implicit_classmethod_names():
    assert implicit_classmethod("__init_subclass__")
    assert implicit_classmethod("__class_getitem__")
    for name in ("__new__", "__init__", "__getitem__", "init_subclass"):
        assert not implicit_classmethod(name)


def test_hook_methods_compile_as_class_methods():
    codegen, _text = _codegen(
        "class Base:\n    def __init_subclass__(cls):\n        pass\n"
        "    def __class_getitem__(cls, item):\n        return cls\n"
        "    def other(self):\n        return self\n"
    )
    kinds = codegen.class_lowering.classes["Base"].method_kinds
    assert kinds["__init_subclass__"] == "classmethod"
    assert kinds["__class_getitem__"] == "classmethod"
    assert kinds["other"] == "instance"


def _hook_calls(text):
    return len(re.findall(r"call [^\n]*@py_class_init_subclass\(", text))


@pytest.mark.parametrize("source,count", [
    ("class Plain:\n    pass\n", 0),
    ("class Plain(object):\n    pass\n", 0),
    ("class Numbers(list):\n    pass\n", 0),
    ("class Base:\n    pass\n\n\nclass Sub(Base):\n    pass\n", 1),
    ("class A:\n    pass\n\n\nclass B(A):\n    pass\n\n\nclass C(B, A):\n    pass\n", 2),
])
def test_class_with_a_class_base_runs_the_hook(source, count):
    # object.__init_subclass__ does nothing, so a class over only object
    # and builtin types skips the run-time step.
    assert _hook_calls(_codegen(source)[1]) == count


def test_reference_output():
    result = subprocess.run([sys.executable, "-c", PROGRAM], capture_output=True, text=True, timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, OUTPUT, "")


@pytest.mark.integration
def test_native_program_matches_cpython(tmp_path, pcc_runtime_archive):
    source = tmp_path / "class_hooks.py"
    source.write_text(PROGRAM)
    binary = source.with_suffix("")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/usr/bin/false", PCC_HOST_PCC="/usr/bin/false")
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(binary)], env=environment, capture_output=True, text=True, timeout=20)
    assert (result.returncode, result.stdout, result.stderr) == (0, OUTPUT, "")
