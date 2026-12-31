"""An int-typed attribute read takes the ordinary read's field decision.

``self.token = 5`` declares an int instance field. The exact-int read of
``X.token`` loaded that field slot from whatever ``X`` was, so the class
object ``Plain`` was read as an instance and ``Plain.token`` raised
AttributeError. A class attribute that may be a data descriptor (here the
result of ``make()``, or a ``Desc()`` with ``__set__``) must be read by name
on an instance too: a data descriptor's ``__get__`` wins over the instance
(Language Reference 3.3.2.1). Only a declared field that hides a literal
class value is read by its slot.
"""
from __future__ import annotations

import re
import textwrap

import pytest

from tests.python.owned_regression_support import (
    assert_owned_program,
    assert_reference_program,
    explicit_owned_runtime,
)
from tests.python.test_shared_call_binding import _emit, _function


def _calls(body, helper):
    return re.findall(r"\bcall [^\n]*@" + helper + r"\(([^\n]*)\)", body)


_PLAIN = (
    "class Token:\n    pass\n"
    "def make():\n    return Token()\n"
    "class Plain:\n    token = make()\n"
    "    def __init__(self):\n        self.token = 5\n"
)


def test_class_object_receiver_is_not_read_as_an_instance():
    body = _function(_emit(_PLAIN + "def probe(p: Plain):\n    return Plain.token is p.token\n"))
    assert not [args for args in _calls(body, "py_instance_get_field_named")
                if args.startswith("ptr %cls.")], body
    assert _calls(body, "py_obj_getattr")


def test_possible_data_descriptor_class_value_keeps_the_by_name_read():
    body = _function(_emit(_PLAIN + "def probe(p: Plain):\n    return p.token + 1\n"))
    assert not _calls(body, "py_instance_get_field_named"), body
    assert _calls(body, "py_obj_getattr")


def test_field_hiding_a_literal_class_value_is_read_as_a_declared_field():
    source = ("class Lit:\n    token = 0\n"
              "    def __init__(self):\n        self.token = 6\n"
              "    def own(self):\n        return self.token + 1\n"
              "def probe(q: Lit):\n    return q.token + 1\n")
    text = _emit(source)
    # Method dispatch suggests the class of ``self``: its slot is read, with a check of the name.
    own = _function(text, "user_binding_Lit_own")
    fields = _calls(own, "py_instance_get_field_named")
    assert len(fields) == 1 and ", i32 0, ptr " in fields[0], own
    assert not _calls(own, "py_obj_getattr")
    # An annotation does not prove ``q``: the runtime checks its class.
    body = _function(text)
    fields = _calls(body, "py_obj_get_declared_field")
    assert len(fields) == 1 and "@.pyattr.token" in fields[0], body
    assert not _calls(body, "py_instance_get_field_named")
    assert not _calls(body, "py_obj_getattr")


_ALIAS_CLASSES = """class Node:
    type = None
    def assign(self, value):
        self.type = value

class Literal(Node):
    pass

class Integer(Literal):
    type = 4
"""


@pytest.mark.parametrize("binding", [
    "cls = Literal",
    "cls = Literal\n    if flag:\n        cls = Integer",
    "cls = Literal\n    if flag:\n        cls = Literal()",
    "cls = Integer() if flag else Integer",
    "alias = Integer\n    cls = alias",
])
def test_class_alias_is_not_a_proven_instance(binding):
    # Language Reference 3.3.2.1. A class and an instance sharing a
    # declaration have distinct attribute lookup protocols.
    program = _ALIAS_CLASSES + "\ndef probe(flag):\n    " + binding + "\n    return cls.type\n"
    body = _function(_emit(program))
    assert not _calls(body, "py_instance_get_field_named")
    assert not _calls(body, "py_obj_get_declared_field")
    assert _calls(body, "py_obj_getattr")


def test_constructor_arms_keep_their_common_instance_layout():
    body = _function(_emit(_ALIAS_CLASSES + """
def probe(flag):
    item = Literal()
    if flag:
        item = Integer()
    return item.type
"""))
    assert len(_calls(body, "py_obj_get_declared_field")) == 1
    assert not _calls(body, "py_obj_getattr")


def test_module_attribute_class_receiver_is_not_read_as_an_instance(tmp_path):
    from pcc.frontends.python.pipeline import compile_python_multi
    provider = tmp_path / "field_provider.py"
    provider.write_text(_PLAIN)
    consumer = tmp_path / "field_consumer.py"
    consumer.write_text("import field_provider as model\n"
                        "def main():\n    p = model.Plain()\n"
                        "    alias = model.Plain\n"
                        "    print(alias.token is model.Plain.token)\n"
                        "    print(model.Plain.token is not p.token)\n"
                        "main()\n")
    output = tmp_path / "fields.ll"
    compile_python_multi([str(consumer), str(provider)], str(output),
                         module_names=["field_consumer", "field_provider"],
                         entry_module="field_consumer", emit_llvm_only=True,
                         backend="self", ir_scaffold_mode="on")
    body = re.search(r"^define [^\n]*@user_field_consumer_main\([^\n]*\) \{\n(.*?)^\}",
                     output.read_text(), re.M | re.S).group(1)
    # Only the instance ``p`` may be read by slot; ``model.Plain`` is the
    # class object.
    receivers = [args.split(",")[0] for getter in ("py_instance_get_field_named", "py_obj_get_declared_field")
                 for args in _calls(body, getter)]
    assert all(receiver.startswith("ptr %p.") for receiver in receivers), receivers


PROGRAM = textwrap.dedent('''\
    class Token:
        pass

    def make():
        return Token()

    class Plain:
        token = make()
        def __init__(self):
            self.token = 5

    class Lit:
        token = 0
        def __init__(self):
            self.token = 6

    class Desc:
        def __get__(self, obj, owner):
            if obj is None:
                return 40
            return obj.raw + 1
        def __set__(self, obj, value):
            obj.raw = value * 2

    class Guarded:
        token = Desc()
        def __init__(self):
            self.token = 7

    def main():
        p = Plain()
        print(p.token, type(Plain.token).__name__, Plain.token is not p.token)
        q = Lit()
        print(q.token, Lit.token)
        g = Guarded()
        print(g.token, Guarded.token)
        print("CLASS_ATTR_INT_FIELD_OK")

    main()
''')

EXPECTED = "5 Token True\n6 0\n15 40\nCLASS_ATTR_INT_FIELD_OK\n"


ALIAS_PROGRAM = _ALIAS_CLASSES + """
def factory(flag):
    cls = Literal
    if flag:
        cls = Integer
    alias = cls
    item = cls()
    print(alias.type is cls.type, cls.type, item.type)
    item.assign(9)
    print(cls.type, item.type)
    if flag:
        alias = item
    print(alias.type)

def run():
    factory(False)
    factory(True)

run()
"""


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_class_alias_reference_and_native(python_program_compiler, request,
                                          explicit_owned_runtime, tmp_path, capfd):
    expected = "True None None\nNone 9\nNone\nTrue 4 4\n4 9\n9\n"
    assert_reference_program(ALIAS_PROGRAM, expected, tmp_path)
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(ALIAS_PROGRAM, expected, tmp_path, python_program_compiler,
                         mode, explicit_owned_runtime, capfd)


def test_class_attribute_int_field_reference_program(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_class_attribute_int_field_native(python_program_compiler, request,
                                          explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, EXPECTED, tmp_path,
                         python_program_compiler, mode, explicit_owned_runtime, capfd)
