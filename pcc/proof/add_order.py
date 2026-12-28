"""``py_obj_add`` may join two strs, two lists or two tuples before it asks anything else.

It has cases for a float with a number, for the types of an extension, for a
sequence and an object of a class that inherits it, for objects of classes, for
numbers and for bytes. ``texts``, ``lists`` and ``tuples``: none of them takes
two of the same of these three, whatever types extensions have. Two of them
come to the case that refuses every operand after a sequence of this sort, and
to join them before that one is what the function did.

``add_order_source.py`` has the cases as the runtime has them.
"""
from __future__ import annotations

from pcc.proof.add_order_source import case_of, list_refused, list_tag, str_tag, text_refused, tuple_refused, tuple_tag
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Nat


def texts(extensions: Nat) -> Eq[case_of(str_tag(), str_tag(), extensions), text_refused()]:
    return Refl()


def lists(extensions: Nat) -> Eq[case_of(list_tag(), list_tag(), extensions), list_refused()]:
    return Refl()


def tuples(extensions: Nat) -> Eq[case_of(tuple_tag(), tuple_tag(), extensions), tuple_refused()]:
    return Refl()
