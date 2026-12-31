"""Read how a call of a program's class makes the instance, by the general call and from the record of the class.

``python -m pcc.proof.extract_class_making`` reads ``_class_making_lookup`` and
``_direct_class_call`` of ``py_class_special.py`` and the part of
``_py_obj_call_body`` that calls a class, and prints
``pcc/proof/class_making_source.py``. A test repeats this. ``ways.py`` goes
through the functions; the tables below belong to what is trusted.

Known here: ``_class_has_plain_bases`` or ``_class_making_of_bases`` has said
what ``__new__`` the bases have (``container_construction.py`` has the classes
over a container), so the class is none of the builtin type objects and is not made by tuple,
dict, list, set, frozenset, bytearray, a number, a descriptor or ``type``; an
exception has no members of its own and no ``__new__`` of the program; the call
has no exception from before and memory for the instance. The roots of the
quick call let go of the instance where the general one does it itself.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.ways import RUNTIME, Unsupported, Ways, events, functions_of, put, statements, written

FILES = ("py_class_special.py",)
BODY, STATE = "py_obj_ops_dispatch.py", "py_exc_objects.py"
KINDS = {"plain": 1024, "raised": 2048, "text": 4096}
NAMES = {"_MAKES_OTHER": 0, "_MAKES_PLAIN": 1024, "_MAKES_EXCEPTION": 2048, "_MAKES_TEXT": 4096, "_DIRECT_VALUES": 8}

QUESTIONS = (
    "metaclass", "calls", "has_new", "first", "new_put", "init_put", "has_init", "compiled", "objects", "retired", "words", "many", "some", "one", "several", "named", "failed", "odd",
)
HEAD = '''"""How a call of a program's class makes the instance, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_class_making``. Do not edit: change
the runtime and write it again.

Of the class. ``metaclass``: it has one other than ``type``; ``calls``: that has a
``__call__``; ``has_new``, ``new_put``: a ``__new__`` stands in its body, or was
assigned; ``first``: str or an exception comes before the class with that body;
``has_init``: it finds an ``__init__``; ``init_put``: one that is no method of a
class body; ``compiled``: it is a function; ``objects``: it is ``object``'s own;
``retired``: another thread changed a class since the record was found.
Of the call. ``some``: it has arguments; ``one``, ``several``: so many positional
ones; ``many``: more than eight; ``named``: it has keywords; ``words``: the values
are in the caller's slots, not in a tuple. ``failed``, ``odd``: the ``__init__``
raised, or returned something.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Kept(Data):
    """What an exception keeps as its ``args``."""


@dataclass(frozen=True)
class Nothing(Kept):
    """No argument."""


@dataclass(frozen=True)
class First(Kept):
    """The one argument."""


@dataclass(frozen=True)
class All(Kept):
    """The tuple of them."""
''' + events((
    ("Instance", "object.__new__ has made the instance."), ("Text", "str.__new__ has."), ("New", "The ``__new__`` of the class has."),
    ("Init", "The ``__init__`` ran with the instance and the arguments of the call."), ("Fails", "The call ends with its exception."),
    ("Refuses", "The call raises TypeError."), ("Other", "Something else decides."),
)) + '''

@dataclass(frozen=True)
class Keep(Event):
    """BaseException.__new__ has made the instance, which keeps this."""

    what: Kept
'''
FLAGGED = "load_i32({0}, PYOBJECTHEADER_FLAGS_OFFSET) & {1}"


def constants(names):
    return {name: ast.Constant(value) for name, value in names.items()}


def lookup(functions, kind):
    """``_class_making_lookup`` where the bases have this ``__new__``."""
    ways = Ways(functions, {
        "_class_has_plain_bases(cls)": kind == "plain", "ptr_is_null(metaclass)": "(not metaclass)", "py_builtin_type_class_tag(metaclass) != PY_TYPE_CLASS": "metaclass",
        "_ptr_is_class(metaclass)": True, "ptr_is_null(entry)": False, "load_i32(entry, 12) != _SELECTS_NOTHING": "calls",
        "ptr_is_null(py_class_lookup(cls, cstr('__new__')))": "(not has_new)", "_object_overrides(cls, cstr('__new__'))": "new_put",
        "py_class_init_is_assigned(cls)": "init_put", "ptr_is_null(init)": "(not has_init)",
        "is_tagged_int(init) != 0 or load_i32(init, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC": "(not compiled)",
        "ptr_is_null(load_ptr(init, _FUNC_VECTOR_DESCRIPTOR_OFFSET)) != 0 and _object_overrides(cls, cstr('__init__')) == 0": "objects",
    }, {}, quiet=(
        "store_ptr(init_out, 0, null())", "metaclass = _metaclass(cls)", "making: int = 1024", "kind: int = 0",
        *(() if kind == "plain" else (
            "made = stack_alloc(8)", "store_i32(made, 0, 0)", "kind = _container_class_constructor(cls, made)", "making = _class_making_of_bases(cls)")),
        "entry = _class_special_selection(metaclass, _SPECIAL_CALL)", "init = py_class_lookup(cls, cstr('__init__'))", "store_ptr(init_out, 0, init)",
    ))
    number = KINDS[kind]
    body = put(statements(functions["_class_making_lookup"]), constants({"making": number, "kind": 0}))
    return ways, ways.write("_class_making_lookup", {"0": "False", str(number): "True"}, body)


#: The arguments that BaseException.__new__ keeps, and those that the ``__init__`` gets.
KEPT = "made = pcc_exception_new_kept(cls, {0}, {1})"
LENGTH = "count: int = 0 if ptr_is_null(args) != 0 else py_tuple_len(args)"


def quick(functions, kind):
    """``_direct_class_call`` with that record."""
    number = KINDS[kind]
    ways = Ways(functions, {
        "ptr_is_null(load_ptr(entry, 16))": "(not has_init)", "ptr_is_null(init)": "retired",
        "ptr_is_null(load_ptr(roots, _DIRECT_CALL_INIT * C_POINTER_SIZE))": "(not has_init)",
        "counts > 255": "(words and named)", "named != 0": "named", "given > 8": "(words and many)", "given == 1": "(one and words)", "count > 1": "several", "count == 1": "(one and (not words))",
        "ptr_is_null(made)": False, "ptr_is_null(load_ptr(roots, _DIRECT_CALL_RESULT * C_POINTER_SIZE))": False,
        "ptr_is_null(null())": True, "counts > 0": "(words and some)",
        "ptr_is_null(returned)": "failed", "ptr_eq(returned, global_load_ptr('py_None')) == 0": "odd",
    }, {
        KEPT.format("args", 1): "Keep(All())", KEPT.format("load_ptr(args, PYTUPLEOBJECT_ITEMS_OFFSET)", 0): "Keep(First())",
        KEPT.format("load_ptr(load_ptr(sources, 0), 0)", 0): "Keep(First())", KEPT.format("null()", 0): "Keep(Nothing())",
        "made = py_str_subclass_new(cls, args, null())": "Text()",
        "store_ptr(roots, _DIRECT_CALL_RESULT * C_POINTER_SIZE, py_instance_new(load_ptr(roots, _DIRECT_CALL_CALLABLE * C_POINTER_SIZE)))": "Instance()",
        "py_obj_call_keywords_borrowed_roots(init_slot, instance_slot, sources, counts, returned_slot, null())": "Init()",
        "py_obj_call_vector_borrowed_roots(init_slot, instance_slot, sources, counts, returned_slot, 1)": "Init()",
        BY_TUPLE: "Init()",
    }, quiet=(
        "init = _attr_res_hold(entry)", "store_ptr(roots, _DIRECT_CALL_INIT * C_POINTER_SIZE, init)", "args_slot = ptr_add(roots, _DIRECT_CALL_ARGS * C_POINTER_SIZE)",
        "given: int = int(counts) & 255", "named: int = 0", *(ast.unparse(node) for node in put(CALLED, constants({**NAMES, "making": number}))), "args = load_ptr(args_slot, 0)", "cls = load_ptr(roots, _DIRECT_CALL_CALLABLE * C_POINTER_SIZE)", LENGTH,
        "store_ptr(roots, _DIRECT_CALL_RESULT * C_POINTER_SIZE, made)",
        "init_slot = ptr_add(roots, _DIRECT_CALL_INIT * C_POINTER_SIZE)", "instance_slot = ptr_add(roots, _DIRECT_CALL_RESULT * C_POINTER_SIZE)",
        "returned_slot = ptr_add(roots, _DIRECT_CALL_INIT_RESULT * C_POINTER_SIZE)", "returned = load_ptr(roots, _DIRECT_CALL_INIT_RESULT * C_POINTER_SIZE)",
    ), into=("_direct_builtin_new", "_direct_class_init"), stops={
        # The call releases what its roots own, the instance among them.
        "return _special_error(cstr('class __init__ returned NULL without setting an exception'))": (-1, "Fails()"),
        "_object_typed_error(cstr(\"__init__() should return None, not '\"), returned, cstr(\"'\"))": (-1, "Refuses()"),
    }, follows=("owner",), substitutions=("null()",))
    body = statements(functions["_direct_class_call"])
    if [ast.unparse(node) for node in body[:3]] != RECORD:
        raise Unsupported("_direct_class_call")
    return ways, ways.write("_direct_class_call", {"0": "True", "-1": "True", "1": "False"}, put(body[3:], constants({"making": number})))


#: Whether the call has keywords, in words after the values or in a mapping, and the tuple of the values.
CALLED = ast.parse("""
if counts > 255 or ptr_is_null(load_ptr(roots, _DIRECT_CALL_KEYWORDS * C_POINTER_SIZE)) == 0:
    named = 1
if given > 1 or given == 1 and making == _MAKES_TEXT:
    words = stack_alloc(_DIRECT_VALUES * C_POINTER_SIZE)
    index: int = 0
    while index < given:
        store_ptr(words, index * C_POINTER_SIZE, load_ptr(load_ptr(sources, index * C_POINTER_SIZE), 0))
        index = index + 1
    store_ptr(args_slot, 0, py_tuple_of_values(words, given, 0))
    if ptr_is_null(load_ptr(args_slot, 0)) != 0:
        return -1
""").body
BY_TUPLE = (
    "store_ptr(returned_slot, 0, py_obj_call_method_kwargs(load_ptr(init_slot, 0), load_ptr(instance_slot, 0), "
    "load_ptr(roots, _DIRECT_CALL_ARGS * C_POINTER_SIZE), load_ptr(roots, _DIRECT_CALL_KEYWORDS * C_POINTER_SIZE)))"
)
RECORD = [
    "cls = load_ptr(roots, _DIRECT_CALL_CALLABLE * C_POINTER_SIZE)", "entry = _class_making(cls)",
    "making: int = 0 if ptr_is_null(entry) != 0 else load_i32(entry, 12)",
]

#: Builtin type objects that the general call knows by their addresses, and what other builtin bases answer.
BUILTINS = (
    "none", "ellipsis", "notimplemented", "builtin_function", "function", "method",
)
NO_BUILTIN = {
    **{f"ptr_eq(callable, global_load_ptr('pcc_type_cls_{name}'))": False for name in BUILTINS},
    FLAGGED.format("callable", "PY_FLAG_IMMORTAL"): False,
    "descriptor_tag == PY_TYPE_STATICMETHOD or descriptor_tag == PY_TYPE_CLASSMETHOD or descriptor_tag == PY_TYPE_PROPERTY": False,
    **{f"descriptor_tag == {tag}": False for tag in (
        "PY_TYPE_CLASS", "PY_TYPE_WEAKREF", "PY_TYPE_BOOL", "PY_TYPE_LIST", "PY_TYPE_TUPLE", "PY_TYPE_SET", "-6")},
    "descriptor_tag == PY_TYPE_FLOAT or _constructor_tag(descriptor_tag) != 0": False, "exception_tag >= 0": False,
    "py_class_is_tuple_subclass(callable)": False, "ptr_eq(callable, global_load_ptr('pcc_slice_cls'))": False, "adapter >= 0": False,
    "nargs == 1 and nkwargs == 0 and (ptr_is_null(global_load_ptr('pcc_type_cls_bytearray')) == 0)": False,
    FLAGGED.format("made_class", "PY_FLAG_CLASS_DICT_SUBCLASS"): False,
}


def new(functions, kind):
    """``_class_call_new``."""
    raised = kind == "raised"
    ways = Ways(functions, {
        "ptr_is_null(assigned)": "(not new_put)", "ptr_is_null(new_method)": "(not has_new)", "ptr_is_null(null())": True,
        "pcc_class_builtin_allocates(callable_obj)": "first" if kind != "plain" else False, "py_class_is_str_subclass(callable_obj)": kind == "text",
        "py_class_derives_type(callable_obj)": False, "ptr_is_null(frozen) == 0 or py_err_occurred() != 0": False,
        "ptr_is_null(wrapped) == 0 or py_err_occurred() != 0": False,
        "is_tagged_int(new_method)": False, "load_i32(new_method, 8) != PY_TYPE_FUNC": False, "ptr_is_null(created)": False,
        FLAGGED.format("callable_obj", "_EXCEPTION_SUBCLASS_CLASS_FLAG"): raised,
    }, {} if raised else {MAKES: "Instance()"}, quiet=(
        *((MAKES,) if raised else ()),  # Keep() is both: pcc_exception_new_kept makes the instance too.
        "assigned = py_class_new_override(callable_obj)", "new_method = py_class_lookup(callable_obj, cstr('__new__'))",
        "frozen = py_frozenset_subclass_new(callable_obj, args, kwargs)", "wrapped = pcc_descriptor_subclass_new(callable_obj, args, kwargs)",
    ), stops={
        "return _class_call_new_method(new_method, callable_obj, args, kwargs)": (1, "Other()"),
        "created = _class_call_new_method(assigned, callable_obj, args, kwargs)": (1, "Other()"),
        "return py_str_subclass_new(callable_obj, args, kwargs)": (1, "Text()"), "return py_exception_new_args(created, args)": (1, KEEPS),
    }, follows=("new_method",), substitutions=("null()",))
    return ways, ways.write("_class_call_new", {"created": "True", "1": "True"})


def general(functions, kind):
    """The part of ``_py_obj_call_body`` for a class."""
    raised = kind == "raised"
    ways = Ways(functions, {
        "py_obj_call_context_is_deferred()": False, "include_metaclass != 0": True, "ptr_is_null(metaclass_result)": "(not (metaclass and calls))",
        "py_err_occurred()": False, **NO_BUILTIN, "ptr_is_null(null())": True, "nkwargs != 0": "named", "nkwargs == 0": "(not named)",
        "nargs != 0": "some", "py_class_takes_no_arguments(callable)": "(not has_init)" if kind == "plain" else False,
        "ptr_is_null(inst)": False, "ptr_is_null(made_class)": False, "py_class_init_is_assigned(made_class)": "init_put",
        "ptr_is_null(init_method)": "(not has_init)", "_type_of(init_method) == PY_TYPE_FUNC": "compiled",
        "ptr_eq(out, global_load_ptr('py_None')) == 0": "odd", "ptr_is_null(out)": "failed",
        FLAGGED.format("made_class", "_EXCEPTION_SUBCLASS_CLASS_FLAG"): raised,
        "family == 0 or family == 14": True, "family == 14 and own_new != 0": False, "family == 14 or (family == 0 and own_new == 0)": True,
        "_exc_check_keywords(family, load_ptr(made_class, PYCLASSOBJECT_NAME_OFFSET), kwargs)": "named",
    }, {
        "inst = _class_call_new(callable, args, kwargs)": "New()", "out = py_obj_call_method_kwargs(init_method, inst, args, kwargs)": "Init()",
    }, quiet=(
        "metaclass_result = py_class_metaclass_call(callable, args, kwargs)", "nargs: int = 0",
        "if ptr_is_null(args) == 0:\n    nargs = py_tuple_len(args)", "nkwargs: int = 0", NAMED,
        "descriptor_tag: int = py_builtin_type_class_tag(callable)", "exception_tag: int = _builtin_exception_class_tag(callable)",
        "adapter: int = py_iter_adapter_class_kind(callable)", "made_class = _constructed_class(inst, callable)",
        "init_method = _class_initializer(made_class)", "py_decref(init_method)", "py_decref(out)", "family: int = py_exc_member_family(made_class)", "own_new: int = 0",
        "own_new = py_class_exception_override(made_class, cstr('__new__'))",
    ), into=("_exception_base_init",), stops={
        "return metaclass_result": (1, "Other()"), "initialized: int = py_class_assigned_init(inst, made_class, args, kwargs)": (1, "Other()"),
        "_raise_class_takes_no_arguments(callable)": (1, "Refuses()"), "_exception_base_init: py_decref(inst)": (1, "Refuses()"),
        "py_raise_type_named_error(cstr(\"__init__() should return None, not '\"), out, cstr(\"'\"))": (1, "Refuses()"),
        "py_decref(inst)": (1, "Fails()"),
    }, follows=("owner",), substitutions=("null()",))
    (body,) = (node.body for node in statements(functions["_py_obj_call_body"]) if isinstance(node, ast.If) and ast.unparse(node.test) == "tag == PY_TYPE_CLASS")
    return ways, ways.write("_py_obj_call_body", {"inst": "True", "1": "True"}, body)


MAKES = (
    "created = _require_call_result(py_instance_new(callable_obj), cstr('py_instance_new'), "
    "cstr('py_instance_new returned NULL without setting an exception'))"
)
KEEPS = "Keep(All() if several else (First() if one else Nothing()))"
NAMED = """if ptr_is_null(kwargs) == 0 and ptr_eq(kwargs, global_load_ptr('py_None')) == 0:
    if _type_of(kwargs) == PY_TYPE_DICT:
        nkwargs = py_dict_len(kwargs)"""


#: What the state of an exception keeps of its arguments, and that BaseException.__new__ gives it those of the call.
KEEPS_ARGS = {
    "py_exc_set_args": """
if count == 1:
    replacement = pcc_gc_load_ptr(null(), ptr_add(owned, _SET_ARGS_ITEM))
elif count > 1:
    replacement = pcc_gc_load_ptr(null(), ptr_add(owned, _SET_ARGS_TUPLE))""",
    "_exc_init_slots": """
rc = py_exc_state_setattr(load_ptr(slots, _EXC_INIT_RECEIVER * C_POINTER_SIZE), cstr("args"), load_ptr(slots, _EXC_INIT_ARGS * C_POINTER_SIZE))""",
    "_exception_new_kept": "store_ptr(slots, 0, py_instance_new(cls))",
}


#: The ``__init__`` of the general call is the one that py_class_lookup finds, as a
#: reference that no writer of the method table can take away before the call.
INITIALIZER = """
guarded: int = 0
if pcc_gc_counts_alone() == 0:
    pcc_py_gc_minor_graph_lock()
    guarded = 1
found = py_class_lookup(cls, cstr("__init__"))
if ptr_is_null(found) == 0 and _type_of(found) == PY_TYPE_FUNC:
    py_incref(found)
if guarded != 0:
    pcc_py_gc_minor_graph_unlock()
return found"""


def finds_initializer(functions):
    if [ast.unparse(node) for node in statements(functions["_class_initializer"])] != [ast.unparse(node) for node in ast.parse(INITIALIZER).body]:
        raise Unsupported("_class_initializer")


def keeps_args(functions):
    for name, text in KEEPS_ARGS.items():
        (wanted,) = map(ast.unparse, ast.parse(text).body)
        if [ast.unparse(node) for node in ast.walk(functions[name]) if isinstance(node, ast.stmt)].count(wanted) != 1:
            raise Unsupported(name)


#: The call that asks for the quick way of an exception: no argument or one, in words, for the only thread.
ALONE = """
if (counts == 0 or counts == 1) and pcc_gc_counts_alone() != 0 and ptr_is_null(load_ptr(result_slot, 0)) != 0:
    status: int = _exception_call_alone(cls, sources, counts, result_slot)
    if status <= 0:
        return i64(status)"""


def alone(functions, _kind):
    """``_exception_call_alone``."""
    (wanted,) = map(ast.unparse, ast.parse(ALONE).body)
    if ast.unparse(statements(functions["py_class_call_borrowed_roots"])[1]) != wanted:
        raise Unsupported("py_class_call_borrowed_roots")
    ways = Ways(functions, {
        "ptr_is_null(entry) != 0 or load_i32(entry, 12) != _MAKES_EXCEPTION": False,
        "ptr_is_null(load_ptr(entry, 16))": "(not has_init)", "counts == 1": "one", "ptr_is_null(made)": False,
        "pcc_gc_publish_owned_root(result_slot) == 0": True,
    }, {
        KEPT.format("load_ptr(load_ptr(sources, 0), 0)", 0): "Keep(First())", KEPT.format("null()", 0): "Keep(Nothing())",
    }, quiet=("entry = _class_making(cls)", "store_ptr(result_slot, 0, made)"))
    return ways, ways.write("_exception_call_alone", {"0": "True", "1": "False"}, statements(functions["_exception_call_alone"]))


TITLES = {
    lookup: ("recorded", "``_class_making_lookup``: whether the record of the class says how to make {}."),
    quick: ("made", "``_direct_class_call`` from the record, for {}."),
    alone: ("alone", "``_exception_call_alone`` with that record, for {}."),
    new: ("allotted", "``_class_call_new``, which makes {}."),
    general: ("called", "The general call, ``_py_obj_call_body``, of {}."),
}
MADE = {"plain": "an instance of a plain class", "raised": "an exception", "text": "a str"}


def translate(root=RUNTIME):
    source = functions_of(root, *FILES)
    quick_way = {name: put([function], constants(NAMES))[0] for name, function in source.items()}
    long_way = functions_of(root, BODY)
    keeps_args({**long_way, **functions_of(root, STATE)})
    finds_initializer(long_way)
    text = HEAD
    for part, those in ((lookup, quick_way), (quick, quick_way), (alone, source), (new, long_way), (general, long_way)):
        left = []
        for kind in KINDS if part is not alone else ("raised",):
            ways, expression = part(those, kind)
            title, about = TITLES[part]
            text += written(f"{title}_{kind}", about.format(MADE[kind]), expression, QUESTIONS)
            left.append((set(ways.asks) | set(ways.happens) | set(ways.stops) | ways.quiet) - ways.used)
        if set.intersection(*left):
            raise Unsupported(f"unused: {sorted(set.intersection(*left))}")
    return text


if __name__ == "__main__":
    sys.stdout.write(translate(*sys.argv[1:]))
