"""``cls(...)`` and ``x.__class__(...)`` construct the receiver's class.

That class is most often the lexical one, which then takes the ordinary
constructor call: ``Instruction.from_text`` in the IR mutator spent a fifth of
a pcc1 pass phase in the runtime callable binder (an argument tuple, a keyword
dict and ``py_obj_call_slots``). It can also be a subclass that no export table
shows, declared in a function or made by ``type()``: the compiler compares the
class at run time and leaves every other class to the binder.
"""

import os
import re
import subprocess

import pytest

from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.pipeline_context import build_closed_world_context
from pcc.frontends.python.type_infer import infer_module


SHAPES = '''class Final:
    def __init__(self, text, size=0):
        self.text = text
        self.size = size

    @classmethod
    def parse(cls, text):
        return cls(text=text, size=len(text))

    def again(self):
        return self.__class__(self.text, size=self.size)


class Base:
    def __init__(self, value):
        self.value = value

    @classmethod
    def make(cls, value):
        return cls(value)
'''

MAIN = '''from clsm_shapes import Base, Final


class Child(Base):
    pass


def main():
    item = Final.parse("abc")
    assert type(item) is Final and item.text == "abc" and item.size == 3
    child = Child.make(4)
    assert type(child) is Child and child.value == 4
    assert type(Base.make(5)) is Base
    made = type("Made", (Final,), {})
    parsed = made.parse("abcd")
    assert type(parsed) is made and parsed.size == 4
    assert type(parsed.again()) is made and parsed.again().text == "abcd"

    class Local(Final):
        def __init__(self, text, size=0):
            super().__init__(text + "!", size)

    local = Local.parse("ab")
    assert type(local) is Local and (local.text, local.size) == ("ab!", 2)
    assert type(local.again()) is Local and local.again().text == "ab!!"
    assert type(Local("x").parse("yz")) is Local
    assert type(item.again()) is Final and item.again().size == 3
    try:
        Final.parse(None)
    except TypeError:
        pass
    else:
        raise AssertionError("len(None)")
    print("CLASSMETHOD_FINAL_OK")


main()
'''


def _write(tmp_path):
    (tmp_path / "clsm_shapes.py").write_text(SHAPES)
    main = tmp_path / "clsm_main.py"
    main.write_text(MAIN)
    return main


def _function_body(text, suffix):
    match = re.search(r"^define [^\n]*@(user_\w*" + suffix + r")\(.*?^}", text, re.M | re.S)
    assert match, suffix
    return match.group(0)


def _shapes_ir(tmp_path, closed_world):
    _write(tmp_path)
    paths = [str(tmp_path / "clsm_shapes.py"), str(tmp_path / "clsm_main.py")]
    modules, exports, derived = build_closed_world_context(paths, ["clsm_shapes", "clsm_main"])
    module = next(module for module in modules if module.name == "clsm_shapes")
    external = {name: value for name, value in exports.items() if name != module.name}
    typed = infer_module(module, external_exports=external, derived_class_map=derived)
    codegen = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
    if closed_world:
        codegen._native_module_exports = exports
    return str(codegen.generate(typed))


@pytest.mark.parametrize("closed_world", [True, False])
def test_the_lexical_class_constructs_directly_and_any_other_binds_at_runtime(
        tmp_path, monkeypatch, closed_world):
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    text = _shapes_ir(tmp_path, closed_world)
    for suffix in ("Final_parse", "Final_again", "Base_make"):
        body = _function_body(text, suffix)
        assert re.search(r"icmp eq ptr %ctor\.checked\.receiver\S*, %ctor\.checked\.own", body), suffix
        owner = suffix.partition("_")[0]
        assert len(re.findall(r"call [^\n]*@user_\w*" + owner + r"___init__\(", body)) == 1, suffix
        assert len(re.findall(r"@py_obj_(?:vector)?call\w*\(", body)) == 1, suffix


@pytest.mark.integration
def test_classmethod_constructors_native(tmp_path, pcc_runtime_archive):
    main = _write(tmp_path)
    output = tmp_path / "clsm_main"
    compile_python(str(main), str(output), backend="self",
                   ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for gc in (0,):
        environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/usr/bin/false",
                           PCC_HOST_PCC="/usr/bin/false", PCC_GC_BACKEND=str(gc))
        environment.pop("LC_ALL", None)
        result = subprocess.run([str(output)], env=environment, capture_output=True,
                                text=True, timeout=20)
        assert (result.returncode, result.stdout, result.stderr) == (
            0, "CLASSMETHOD_FINAL_OK\n", ""), gc
