"""A slot-call operand reads a declared instance field without a by-name lookup.

``str(item.name)`` evaluates ``item.name`` as a slot-call operand. That path
called py_obj_getattr for every attribute, while the ordinary read of the
same expression loads the field slot (emit_self_attr_load). The operand now
takes the ordinary read's decision: a declared field is read by its index
where the receiver's class is proven, and with py_obj_get_declared_field where
an annotation names it; a live class attribute, a property or a class
descriptor keeps the by-name lookup.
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


_CLASS = (
    "class Item:\n"
    "    def __init__(self, name, ready):\n"
    "        self.name = name\n"
    "        if ready:\n"
    "            self.label = 'set'\n"
)


def test_hinted_receiver_reads_the_declared_field():
    body = _function(_emit(_CLASS + "def probe(item: Item):\n    return str(item.name)\n"))
    fields = _calls(body, "py_obj_get_declared_field")
    assert len(fields) == 1 and "@.pyattr.name" in fields[0], fields
    assert not _calls(body, "py_obj_getattr") and not _calls(body, "py_instance_get_field_named")
    # The field is published to its operand root, then checked for NULL.
    assert "attr.name.missing" in body


def test_self_in_a_method_reads_the_declared_field_slot():
    text = _emit(_CLASS + "    def show(self):\n        return str(self.name)\n")
    body = _function(text, "user_binding_Item_show")
    fields = _calls(body, "py_instance_get_field_named")
    assert len(fields) == 1 and ", i32 0, ptr " in fields[0], fields
    assert not _calls(body, "py_obj_getattr")


def test_class_object_receiver_keeps_the_by_name_lookup():
    source = (
        "class Item:\n    name = 'class'\n"
        "    def __init__(self):\n        self.name = 'instance'\n"
        "def probe():\n    return str(Item.name)\n"
    )
    body = _function(_emit(source))
    assert not _calls(body, "py_instance_get_field_named")


def test_unhinted_receiver_keeps_the_by_name_lookup():
    body = _function(_emit(_CLASS + "def probe(item):\n    return str(item.name)\n"))
    assert len(_calls(body, "py_obj_getattr")) == 1
    assert not _calls(body, "py_instance_get_field_named")


@pytest.mark.parametrize("member", (
    # A property is a data descriptor: it wins over the instance.
    "    @property\n    def name(self):\n        return 'property'\n",
    # A class-level descriptor object.
    "    name = Slot()\n",
))
def test_descriptors_keep_the_by_name_lookup(member):
    source = (
        "class Slot:\n"
        "    def __get__(self, obj, owner):\n        return 'descriptor'\n"
        "    def __set__(self, obj, value):\n        pass\n"
        "class Item:\n" + member +
        "    def __init__(self, label):\n        self.label = label\n"
        "def probe(item: Item):\n    return str(item.name)\n"
    )
    body = _function(_emit(source))
    assert _calls(body, "py_obj_getattr")
    assert not [args for args in _calls(body, "py_instance_get_field_named")
                if ", i32 0, ptr " in args]


PROGRAM = textwrap.dedent('''\
    class Item:
        def __init__(self, name, ready):
            self.name = name
            if ready:
                self.label = 'set'

    class Special(Item):
        pass

    class Shown:
        def __init__(self):
            self.text = 'x'

        @property
        def name(self):
            return 'from-property'

    def show(item: Item):
        return str(item.name)

    def label(item: Item):
        return str(item.label)

    def shown(value: Shown):
        return str(value.name)

    def main():
        print(show(Item('a', True)))
        print(show(Special(7, False)))
        print(label(Item('b', True)))
        try:
            label(Item('c', False))
        except AttributeError as error:
            print('missing', 'label' in str(error))
        print(shown(Shown()))
        print('DECLARED_FIELD_OK')

    main()
''')

EXPECTED = "a\n7\nset\nmissing True\nfrom-property\nDECLARED_FIELD_OK\n"


def test_declared_field_operand_reference_program(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_declared_field_operand_native(python_program_compiler, request,
                                       explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, EXPECTED, tmp_path,
                         python_program_compiler, mode, explicit_owned_runtime, capfd)
