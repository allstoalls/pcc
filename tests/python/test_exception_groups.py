"""Exception groups and ``except*`` (PEP 654).

pcc writes the two classes in Python and expands ``except*`` into ordinary
statements. Here the port is loaded beside CPython's own, which runs the
expansion; the compiled program adds generators.
"""
from __future__ import annotations

import contextlib
import ctypes
import io
import subprocess
import sys
import types
from pathlib import Path

import pytest

from pcc.frontends.python.py_lift import parse_and_lift
from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYCLASSOBJECT_MRO_OFFSET,
    PYCLASSOBJECT_STORE_HOOKS_OFFSET,
    PYINSTANCEOBJECT_CLS_OFFSET,
    PY_TYPE_CLASS,
    PY_TYPE_INSTANCE,
    PY_TYPE_TUPLE,
    PYTUPLEOBJECT_ITEMS_OFFSET,
)
from tests.python import parser_tree_as_ast
from tests.python.runtime_body_model import RUNTIME, load_functions

_ROOT = Path(__file__).resolve().parents[2]
_PROGRAM = _ROOT / "tests" / "fixtures" / "native" / "exception_groups.py"


@pytest.fixture
def group_runtime():
    """Run the native group helpers using CPython's BaseException slots."""
    null = object()
    frames = []

    def tag(value):
        if type(value) is tuple:
            return PY_TYPE_TUPLE
        return PY_TYPE_CLASS if issubclass(type(value), type) else PY_TYPE_INSTANCE

    def leave(slots):
        assert frames.pop() is slots
        if len(slots) == C_POINTER_SIZE and slots[0] is not null:
            assert states[id(slots[0])][1] is not null

    def init_exception(exc, family, args, kwargs):
        assert family == 0
        BaseException.__init__(exc, *args, **kwargs)
        return 0

    def matches(value, cls):
        actual = value if tag(value) == PY_TYPE_CLASS else type(value)
        return issubclass(actual, cls)

    def assign(field, exc, value):
        field.__set__(exc[0] if isinstance(exc, list) else exc, None if value is null else value)
        return 0

    def traceback_length(exc):
        return int(BaseException.__traceback__.__get__(exc) is not None)

    # An instance's BaseException state owns a single members slot.
    layouts = {}
    states = {}
    graph = []

    def mark(op, owner, offset, mask, ordering):
        assert op == "or" and offset == PYCLASSOBJECT_STORE_HOOKS_OFFSET
        layouts[owner] = layouts.get(owner, 0) | mask

    def initialized(instance, args):
        BaseException.__init__(instance, *args)
        states[id(instance)] = [instance, null]
        return instance

    def store(owner, address, value):
        assert graph and address == (owner, 72) and owner[1] is null
        owner[1] = value

    def load_item(owner, address):
        if owner is null:
            return load_slot(address, 0)
        if tag(owner) == PY_TYPE_CLASS:
            return owner.__mro__[address // C_POINTER_SIZE]
        if type(owner) is tuple:
            return owner[(address - PYTUPLEOBJECT_ITEMS_OFFSET) // C_POINTER_SIZE]
        obj, offset = address
        assert obj is owner
        if offset == PYINSTANCEOBJECT_CLS_OFFSET:
            return type(owner)
        assert offset == 72
        return owner[1]

    def take(slots):
        value, slots[0] = slots[0], null
        return value

    def load(ptr, offset):
        if isinstance(ptr, type):
            assert offset == PYCLASSOBJECT_MRO_OFFSET
            return ptr.__mro__
        return load_slot(ptr, offset)

    def load_slot(slots, offset):
        if type(slots) is tuple:
            slots, start = slots
            offset += start
        return slots[offset]

    names = ("py_exc_group_classify", "py_exc_group_copy_metadata", "py_exc_mark_group_layout",
             "py_exc_group_new", "py_exc_group_field", "_has_group_layout", "py_exc_layout_count",
             "_next_exc_family")
    runtime = load_functions(RUNTIME / "py_exc_objects.py", names, {
        "null": lambda: null,
        "ptr_is_null": lambda value: value is null,
        "ptr_eq": lambda left, right: left is right,
        "global_load_ptr": lambda name: {"py_None": None}[name],
        "global_addr": lambda name: name,
        "stack_alloc": lambda size: [null] * size,
        "store_ptr": lambda slots, offset, value: slots.__setitem__(offset, value),
        "load_ptr": load,
        "load_i32": lambda cls, offset: len(cls.__mro__),
        "atomic_rmw_i32": mark,
        "atomic_load_i32": lambda owner, offset, order: layouts.get(owner, 0),
        "py_tuple_get": lambda value, index: value[index],
        "py_instance_new": BaseException.__new__,
        "py_exception_new_args": initialized,
        "pcc_gc_store_ptr": store,
        "pcc_gc_take_slot": take,
        "pcc_py_gc_minor_graph_lock": lambda: graph.append(True),
        "pcc_py_gc_minor_graph_unlock": lambda: graph.pop(),
        "ptr_add": lambda ptr, offset: offset if type(ptr) is tuple else (ptr, offset),
        "pcc_gc_frame_enter": lambda name, slots: frames.append(slots),
        "pcc_gc_frame_leave": leave,
        "pcc_gc_store_root": lambda slot, value: slot.__setitem__(0, value),
        "py_cleanup_one_root_preserving_exception": lambda slot: slot.__setitem__(0, null),
        "_type_of": tag,
        "py_exc_matches": matches,
        "py_exc_builtin_class_if_made": lambda i: {
            0: BaseException, 1: Exception, 8: StopIteration, 14: OSError, 20: ImportError,
        }.get(i, null),
        "py_tuple_len": len,
        "pcc_gc_load_ptr": load_item,
        "py_exc_init": init_exception,
        "py_exc_state_ensure_slot": lambda slot: 0,
        "py_exc_state": lambda exc: states.get(id(exc), exc),
        "py_exc_traceback_len": traceback_length,
        "py_exc_traceback_object": BaseException.__traceback__.__get__,
        "py_exc_get_context": BaseException.__context__.__get__,
        "py_exc_get_cause": BaseException.__cause__.__get__,
        "py_exc_set_traceback": lambda exc, tb: assign(BaseException.__traceback__, exc, tb),
        "py_exc_set_context": lambda exc, value: assign(BaseException.__context__, exc, value),
        "py_exc_set_cause": lambda exc, value: assign(BaseException.__cause__, exc, value),
    }, local_helpers=False)
    yield runtime
    assert frames == [] and graph == []


@pytest.fixture
def port(monkeypatch, group_runtime):
    """pcc's module, with CPython's setter for the handled exception."""
    set_handled = ctypes.pythonapi.PyErr_SetHandledException
    set_handled.argtypes, set_handled.restype = [ctypes.py_object], None
    extern = types.ModuleType("pcc.extern")
    extern.c_int64 = extern.c_obj = extern.c_void = None
    registered = []

    def bind(name, arguments, result):
        if name in ("py_exc_group_classify", "py_exc_group_copy_metadata", "py_exc_init",
                    "py_exc_mark_group_layout", "py_exc_group_new", "py_exc_group_field"):
            return group_runtime[name]
        if name == "py_handled_context_set":
            return set_handled
        if name == "py_register_type_alias_constructors":
            # Record the actual owned constructors; the host has no PCC registry.
            return lambda *constructors: registered.append(constructors)
        raise AssertionError("unexpected owned extern: " + name)

    extern.extern = bind
    monkeypatch.setitem(sys.modules, "pcc.extern", extern)

    def load_owned(name):
        path = _ROOT / "pcc" / "stdlib" / (name + ".py")
        module = types.ModuleType(name)
        monkeypatch.setitem(sys.modules, name, module)
        exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), module.__dict__)
        return module

    aliases = load_owned("_pcc_type_alias")
    assert registered == [(aliases.GenericAlias, aliases._union, aliases.Union)]
    return load_owned("_pcc_exception_groups")


def _output(run, source, names):
    shown = io.StringIO()
    with contextlib.redirect_stdout(shown):
        run(source, dict(names, __name__="__main__"))
    return shown.getvalue()


@pytest.mark.parametrize("use_slots", [True, False])
def test_groups_and_except_star_match_cpython(port, monkeypatch, use_slots):
    if not use_slots:
        from pcc.proof import eqsat_star

        monkeypatch.setattr(eqsat_star, "accepts", lambda before, after: False)
    source = _PROGRAM.read_text(encoding="utf-8").split("# Generators")[0]
    expected = _output(exec, source, {})
    names = {"ExceptionGroup": port.ExceptionGroup, "BaseExceptionGroup": port.BaseExceptionGroup}
    assert _output(parser_tree_as_ast.run, source, names) == expected


def test_group_class_has_one_layout_even_through_a_diamond(port, group_runtime):
    class Child(port.ExceptionGroup):
        pass

    class Mixed(port.ExceptionGroup, StopIteration):
        pass

    class BaseExceptionGroup(Exception):
        pass

    count = group_runtime["py_exc_layout_count"]
    assert count(BaseExceptionGroup) == 0
    assert count(port.BaseExceptionGroup) == count(Child) == 1
    assert count(Mixed) == 2


def test_failed_group_initializer_keeps_the_first_error(port, group_runtime):
    failures = []
    empty = group_runtime["null"]()
    group_runtime.update(
        cstr=lambda s: s,
        py_exception_new_args=lambda instance, args: empty,
        py_runtime_error_if_unset=lambda *args: failures.append(args),
    )
    assert group_runtime["py_exc_group_new"](port.ExceptionGroup, (1, 2), (1, 2, 3)) is empty
    assert failures == [("exception group", "cannot initialize group state")]


def test_private_context_only_materializes_for_the_final_merge(port, monkeypatch):
    created = []
    original = port.ExceptStar

    def observe(exc):
        created.append(exc)
        return original(exc)

    monkeypatch.setattr(port, "ExceptStar", observe)
    source = """try:
    raise group
except* ValueError:
    pass
except* KeyError:
    pass
"""
    group = port.ExceptionGroup("whole", [ValueError(), KeyError()])
    parser_tree_as_ast.run(source, {"group": group})
    assert not created
    remaining = port.ExceptionGroup("rest", [ValueError(), IndexError()])
    with pytest.raises(port.ExceptionGroup) as error:
        parser_tree_as_ast.run(source, {"group": remaining})
    assert created == [remaining]
    assert error.value.exceptions == (remaining.exceptions[1],)


def test_star_plan_binds_each_occurrence_and_the_complete_state_chain(monkeypatch):
    from dataclasses import replace

    from pcc.frontends.python import py_parse
    from pcc.ir.eqsat import handlers

    for count in range(1, handlers.MAX_CLAUSES + 1):
        assert handlers.checked_clauses(count) == tuple(range(count))
    assert handlers.checked_clauses(handlers.MAX_CLAUSES + 1) is None
    source = "try: fail()\nexcept* ValueError: f()\nexcept* KeyError: g()\n"

    def expansion():
        return py_parse.parse(source, "case.py").body[0].handlers[0][2][0].names[0][0]

    assert expansion() == "_star_match"
    start, a, b, finish = handlers._search(2)
    for invalid in ((start, replace(a, value=1), replace(b, value=0), finish),
                    (start, a, replace(b, operands=(0,)), finish),
                    (start, a, b, replace(finish, opcode="finish")),
                    (start, a, replace(b, value=True), finish),
                    (start, a, finish)):
        monkeypatch.setattr(handlers, "_search", lambda _: invalid)
        assert expansion() == "ExceptStar"


def test_split_keeps_metadata(port):
    cause = LookupError("cause")
    group = port.ExceptionGroup("g", [ValueError(1), port.ExceptionGroup("n", [TypeError(2)])])
    group.add_note("note")
    try:
        try:
            raise KeyError("context")
        except KeyError:
            raise group from cause
    except port.ExceptionGroup as caught:
        for part in caught.split(ValueError):
            assert part.__traceback__ is caught.__traceback__
            assert (part.__cause__, part.__context__) == (cause, caught.__context__)
            assert part.__notes__ == ["note"] and part.__notes__ is not caught.__notes__


def test_split_only_uses_attribute_hooks_for_notes(port):
    log = []
    names = ("__context__", "__cause__", "__traceback__", "__notes__")

    class Watched(port.ExceptionGroup):
        def __getattribute__(self, name):
            if name in names:
                log.append(("get", name))
            return object.__getattribute__(self, name)

        def __setattr__(self, name, value):
            if name in names:
                log.append(("set", name))
            object.__setattr__(self, name, value)

        def derive(self, excs):
            log.append(("derive", type(excs)))
            return Watched(self.message, excs)

    source = Watched("top", [ValueError(), KeyError()])
    source.__notes__ = ["top"]
    log.clear()
    accepted, rest = source.split(ValueError)
    assert log == [("derive", list), ("get", "__notes__"), ("set", "__notes__")] * 2
    accepted.add_note("accepted")
    assert rest.__notes__ == source.__notes__ == ["top"]
    assert accepted.__notes__ == ["top", "accepted"]


def test_metadata_reloads_groups_after_releasing_old_fields(group_runtime):
    enter = group_runtime["pcc_gc_frame_enter"]
    set_context = group_runtime["py_exc_set_context"]
    source = ExceptionGroup("source", [ValueError()])
    target = ExceptionGroup("target", [KeyError()])
    current_source = ExceptionGroup("current", [ValueError()])
    current_target = ExceptionGroup("current", [KeyError()])
    current_source.__cause__ = KeyError("new")
    slots = []

    def register(name, frame):
        enter(name, frame)
        if name == "pcc_exc_group_borrowed_map":
            slots.append(frame)

    def replace_context(exc, value):
        set_context(exc, value)
        # A release can park. Model a collector rewriting both inputs.
        slots[0][0], slots[0][C_POINTER_SIZE] = current_source, current_target

    group_runtime.update(pcc_gc_frame_enter=register, py_exc_set_context=replace_context)
    group_runtime["py_exc_group_copy_metadata"](source, target)
    assert current_target.__cause__ is current_source.__cause__
    assert not target.__suppress_context__


def test_metadata_failure_releases_owners_before_return(group_runtime):
    errors = []
    group_runtime.update(
        cstr=lambda text: text,
        py_exc_set_traceback=lambda state, tb: -1,
        py_runtime_error_if_unset=lambda owner, message: errors.append(owner),
    )
    old = KeyError()
    target = ExceptionGroup("target", [old])
    target.__cause__ = old
    try:
        raise ExceptionGroup("source", [ValueError()])
    except ExceptionGroup as source:
        group_runtime["py_exc_group_copy_metadata"](source, target)
    assert errors == ["exception group"]
    assert target.__cause__ is old


@pytest.mark.parametrize("name", ["BaseExceptionGroup", "ExceptionGroup"])
def test_group_generic_alias_uses_owned_dependency(port, name):
    import builtins

    cls = getattr(port, name)
    alias = cls[ValueError]
    expected = getattr(builtins, name)[ValueError]
    assert type(alias) is sys.modules["_pcc_type_alias"].GenericAlias
    assert alias.__origin__ is cls
    assert alias.__args__ == expected.__args__
    assert alias.__parameters__ == expected.__parameters__
    assert repr(alias) == repr(expected)


@pytest.mark.parametrize("source, message", [
    ("try: f()\nexcept* A: pass\nexcept B: pass\n", "cannot have both 'except' and 'except*' on the same 'try'"),
    ("try: f()\nexcept A: pass\nexcept* B: pass\n", "cannot have both 'except' and 'except*' on the same 'try'"),
    ("try: f()\nexcept*: pass\n", "expected one or more exception types"),
    ("def g():\n  try: f()\n  except* A:\n    with a: return 1\n", "cannot appear in an except* block"),
    ("for x in y:\n  try: f()\n  except* A:\n    if x: continue\n", "cannot appear in an except* block"),
])
def test_invalid_statements_are_refused(source, message):
    with pytest.raises(SyntaxError):
        compile(source, "m.py", "exec")
    with pytest.raises(Exception, match=message.replace("*", r"\*")):
        parse_and_lift(source, "m.py", "m")


def test_a_loop_or_function_inside_a_handler_can_leave():
    parse_and_lift("try: f()\nexcept* A:\n  for x in y: break\n  def g(): return 1\n", "m.py", "m")

@pytest.mark.integration
def test_compiled_groups_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    expected = subprocess.run([sys.executable, str(_PROGRAM)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "exception_groups"
    python_program_compiler(str(_PROGRAM), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout) == (0, expected.stdout), ran.stderr
