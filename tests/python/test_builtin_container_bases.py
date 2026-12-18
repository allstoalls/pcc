"""Classes deriving from builtin frozenset and bytearray.

Python Language Reference 8.8 (class definitions) and the Data model: a
class may derive from a builtin container, and its instances are containers
of that type. Native pcc classes keep list and set storage for subclasses of
those builtins (tests/python/test_native_list_set_subclasses.py), dict item
storage, and str, tuple and bytes payload views
(tests/python/test_native_bytes_subclasses.py); no layout carries frozenset
or bytearray storage. Such a base was dropped like a foreign one, so the
instances were empty plain objects and builtin methods failed later or gave
wrong answers. Lowering now rejects it with a stable diagnostic
(specs/features/python.json, python.classes.builtin-container-bases); a user
class that happens to be named like one of them is still an ordinary base.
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


@pytest.mark.parametrize("base", ["frozenset", "bytearray"])
def test_builtin_container_base_is_rejected_explicitly(base):
    from pcc.frontends.python.codegen.class_gen import ClassLoweringError

    with pytest.raises(ClassLoweringError) as raised:
        _generate("class Derived(" + base + "):\n    pass\n\n\nvalue = Derived()\n")
    message = str(raised.value)
    assert message.startswith("PCC-PY-BUILTIN-CONTAINER-BASE-UNIMPLEMENTED: ")
    assert "'Derived'" in message and repr(base) in message


def test_user_class_named_like_a_container_and_dict_bases_still_lower():
    text = _generate("class bytes:\n    pass\n\n\nclass Derived(bytes):\n    pass\n\n\n"
                     "class Mapping(dict):\n    pass\n\n\nclass Items(list):\n    pass\n\n\n"
                     "values = Derived(), Mapping(), Items()\n")
    assert "PCC-PY-BUILTIN-CONTAINER-BASE-UNIMPLEMENTED" not in text
