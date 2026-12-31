"""Read which ``__new__`` and ``__init__`` a class over a builtin container runs.

``python -m pcc.proof.extract_container_construction`` reads
``_container_class_constructor`` and ``_program_initializes`` of
``pcc/runtime/py/py_class_special.py`` and ``_inherits_container_method`` of
``py_class_members.py`` and prints
``pcc/proof/container_construction_source.py``. A test repeats this.

This translator is trusted. It checks that they are the ones below, word for
word. The method resolution order of a class ends with ``object``, which the
scan steps over, and has every other class once. ``list``, ``dict`` and
``set`` have a ``__new__`` and an ``__init__``, ``tuple`` only a ``__new__``. A
class of the program has a method when it is in its method table or in its
dictionary. An answer that a dictionary cannot give without a call of the
program counts as yes, and the general call then looks the method up.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

RUNTIME = Path(__file__).resolve().parents[1] / "runtime/py"
SOURCE = RUNTIME / "py_class_special.py"
MEMBERS = RUNTIME / "py_class_members.py"
SCAN = """
if load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & (PY_FLAG_IMMORTAL | _EXCEPTION_SUBCLASS_CLASS_FLAG | _STRUCTSEQ_CLASS_FLAG) != 0:
    return 0
n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
container: int = 0
allocates: int = 0
initializes: int = 0
index: int = 0
while index < n_mro:
    owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
    index = index + 1
    if ptr_is_null(owner) != 0:
        return 0
    if ptr_eq(owner, global_load_ptr('py_object_root_cache')) != 0:
        continue
    tag: int = py_builtin_type_class_tag(owner)
    if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE or tag == PY_TYPE_DICT or (tag == PY_TYPE_SET):
        if container != 0:
            return 0
        container = tag
    elif tag != -2 or load_i32(owner, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL != 0:
        return 0
    elif container == 0 or container == PY_TYPE_TUPLE:
        if container == 0 and _inherits_container_method(owner, cstr('__new__')) == 0:
            allocates = _PROGRAM_ALLOCATES
        if _inherits_container_method(owner, cstr('__init__')) == 0:
            initializes = _PROGRAM_INITIALIZES
if container == 0:
    return 0
if allocates != 0:
    store_i32(made, 0, container | allocates | initializes)
    return 3
if initializes == 0:
    store_i32(made, 0, container)
    return 1
return 0 if container == PY_TYPE_TUPLE else 2
"""
LATER = """
n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
index: int = 0
while index < n_mro:
    owner = pcc_gc_load_ptr(cls, ptr_add(load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET), index * C_POINTER_SIZE))
    tag: int = py_builtin_type_class_tag(owner)
    if tag == container and container != PY_TYPE_TUPLE:
        return 0
    if tag == -2 and _inherits_container_method(owner, cstr('__init__')) == 0:
        return 1
    index = index + 1
return 0
"""
HAS = """
if _class_has_method_entry(cls, name) != 0:
    return 0
attrs = py_class_attrs_dict(cls, 0)
if ptr_is_null(attrs) != 0:
    return 1
found = stack_alloc(C_POINTER_SIZE)
store_ptr(found, 0, null())
status: int = pcc_dict_get_name_bytes(attrs, name, strlen(name), found)
if status > 0:
    py_decref(load_ptr(found, 0))
return 1 if status == 0 else 0
"""


class Unsupported(ValueError):
    pass


def _said(text: str) -> list[str]:
    return [ast.unparse(node) for node in ast.parse(text).body]


def _body(tree: ast.Module, name: str) -> list[str]:
    function, = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name]
    return [ast.unparse(node) for node in function.body if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))]


def translate(source: str | None = None, members: str | None = None) -> str:
    source = SOURCE.read_text(encoding="utf-8") if source is None else source
    members = MEMBERS.read_text(encoding="utf-8") if members is None else members
    special = ast.parse(source)
    for tree, name, text in (
        (special, "_container_class_constructor", SCAN), (special, "_program_initializes", LATER),
        (ast.parse(members), "_inherits_container_method", HAS),
    ):
        if _body(tree, name) != _said(text):
            raise Unsupported(name)
    return TEXT


TEXT = '''"""Which ``__new__`` and ``__init__`` a class over a builtin container runs, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_container_construction``. Do not edit:
change the runtime and write it again. A method resolution order is written
without the ``object`` that ends it.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data, Nat


class Owner(Data):
    """A class of a method resolution order."""


@dataclass(frozen=True)
class Program(Owner):
    """One of the program, and whether it has a ``__new__`` and an ``__init__``."""

    allocates: Bool
    initializes: Bool


@dataclass(frozen=True)
class Container(Owner):
    """list, dict or set, or tuple, which has no ``__init__``."""

    tag: Nat
    initializes: Bool


@dataclass(frozen=True)
class Other(Owner):
    """Any other builtin class."""


class Answer(Data):
    pass


@dataclass(frozen=True)
class General(Answer):
    """0: the general call looks both methods up."""


@dataclass(frozen=True)
class Inherits(Answer):
    """1: neither is the program's."""

    tag: Nat


@dataclass(frozen=True)
class OwnInit(Answer):
    """2: only ``__init__`` is."""


@dataclass(frozen=True)
class OwnNew(Answer):
    """3: ``__new__`` is, and perhaps ``__init__``."""

    tag: Nat
    initializes: Bool


def finished(tag: Nat, has_init: Bool, allocates: Bool, initializes: Bool) -> Answer:
    if allocates:
        return OwnNew(tag, initializes)
    if not initializes:
        return Inherits(tag)
    return OwnInit() if has_init else General()


def after(rest: list[Owner], tag: Nat, has_init: Bool, allocates: Bool, initializes: Bool) -> Answer:
    """The rounds behind the container."""
    match rest:
        case []:
            return finished(tag, has_init, allocates, initializes)
        case [owner, *later]:
            match owner:
                case Program(_, init):
                    return after(later, tag, has_init, allocates, initializes or (not has_init and init))
                case Container(_, _):
                    return General()
                case Other():
                    return General()


def scan(order: list[Owner], allocates: Bool, initializes: Bool) -> Answer:
    """``_container_class_constructor`` until it meets the container."""
    match order:
        case []:
            return General()
        case [owner, *later]:
            match owner:
                case Program(new, init):
                    return scan(later, allocates or new, initializes or init)
                case Container(tag, has_init):
                    return after(later, tag, has_init, allocates, initializes)
                case Other():
                    return General()


def program_initializes(order: list[Owner]) -> Bool:
    """``_program_initializes`` with the container of the class."""
    match order:
        case []:
            return False
        case [owner, *later]:
            match owner:
                case Program(_, init):
                    return True if init else program_initializes(later)
                case Container(_, has_init):
                    return False if has_init else program_initializes(later)
                case Other():
                    return program_initializes(later)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
