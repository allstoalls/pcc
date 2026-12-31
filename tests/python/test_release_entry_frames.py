"""Letting go of a reference makes no frame on its usual way.

Every store to a counted name runs one of these functions. A call that comes
back needs a frame for the whole function unless outline_slow_paths.py moves it
out, which it does for up to four slow paths of a function.
"""

from __future__ import annotations

import re

import pytest

from tests.runtime_build_cache import runtime_module_ir

ENTRIES = (
    "pcc_gc_store_root", "pcc_gc_store_root_take", "pcc_gc_store_root_take_known", "pcc_gc_clear_root",
    "pcc_gc_clear_owned_root", "pcc_gc_release", "pcc_gc_release_known", "py_decref",
)


def _body(text, name):
    return re.search(r"^define [^\n]*@" + re.escape(name) + r"\([^\n]*\{\n(.*?)^}", text, re.M | re.S).group(1)


@pytest.mark.parametrize("name", ENTRIES)
def test_every_call_of_an_entry_is_its_last_step(name, pcc_runtime_archive):
    text = runtime_module_ir(pcc_runtime_archive, "py_obj")
    lines = _body(text, name).splitlines()
    assert "@" + name + ".slow.0(" in text
    assert not [line for line in lines if " alloca " in line]
    for line, following in zip(lines, lines[1:]):
        if re.match(r"  (?:%\S+ = )?(?:tail )?call ", line):
            assert following.startswith("  ret "), line


def test_a_call_with_a_tuple_of_arguments_is_out_of_the_vector_call(pcc_runtime_archive):
    """Its loop would take the registers that keep the slots over the calls before it."""
    text = runtime_module_ir(pcc_runtime_archive, "py_class_create")
    body = _body(text, "py_obj_call_vector_borrowed_roots")
    assert "_call_with_tuple_of_roots(" in body
    assert "@py_tuple_new(" not in body and "@py_tuple_set_item" not in body
