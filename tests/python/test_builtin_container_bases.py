"""Classes deriving from builtin bytearray.

Python Language Reference 8.8 (class definitions) and the Data model: a
class may derive from a builtin container, and its instances are containers
of that type. Native pcc classes keep list, set and frozenset storage for
subclasses of those builtins (tests/python/test_native_list_set_subclasses.py,
tests/python/test_native_class_scope.py), dict item storage, and str, tuple
and bytes payload views (tests/python/test_native_bytes_subclasses.py); no
layout carries bytearray storage. Lowering rejects that base with a stable
diagnostic (specs/features/python.json, python.classes.builtin-container-bases);
a user class that happens to be named like it is still an ordinary base.
"""
from __future__ import annotations

import pytest


def _generate(source):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    module = infer_module(parse_and_lift(source, "container_bases.py", "container_bases"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on", emit_cpy_main_exitcode=False)
    return str(codegen.generate(module))


def test_builtin_container_base_is_rejected_explicitly():
    from pcc.frontends.python.codegen.class_gen import ClassLoweringError

    with pytest.raises(ClassLoweringError) as raised:
        _generate("class Derived(bytearray):\n    pass\n\n\nvalue = Derived()\n")
    message = str(raised.value)
    assert message.startswith("PCC-PY-BUILTIN-CONTAINER-BASE-UNIMPLEMENTED: ")
    assert "'Derived'" in message and "'bytearray'" in message


def test_user_class_named_like_a_container_and_dict_bases_still_lower():
    text = _generate("class bytearray:\n    pass\n\n\nclass Derived(bytearray):\n    pass\n\n\n"
                     "class Mapping(dict):\n    pass\n\n\nclass Items(list):\n    pass\n\n\n"
                     "values = Derived(), Mapping(), Items()\n")
    assert "PCC-PY-BUILTIN-CONTAINER-BASE-UNIMPLEMENTED" not in text


@pytest.mark.parametrize("name", ["complex", "enumerate", "filter", "map", "reversed", "super", "zip"])
def test_other_missing_builtin_layouts_keep_an_explicit_diagnostic(name):
    from pcc.frontends.python.codegen.class_gen import ClassLoweringError

    with pytest.raises(ClassLoweringError, match="PCC-PY-BUILTIN-BASE-UNIMPLEMENTED") as error:
        _generate("class Child(" + name + "):\n    pass\n")
    assert repr(name) in str(error.value)
