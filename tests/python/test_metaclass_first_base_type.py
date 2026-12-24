"""Class statement metaclass selection uses the actual type of resolved bases."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.owned_regression_support import (
    assert_owned_program, assert_reference_program, explicit_owned_runtime,
)
from tests.python.runtime_body_model import load_functions


SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_class.py"
NULL = object()
CONFLICT = (
    "metaclass conflict: the metaclass of a derived class must be a "
    "(non-strict) subclass of the metaclasses of all its bases"
)


class Factory:
    pass


class MoreFactory(Factory):
    pass


class ForeignType:
    """A model token for a class held in the C type registry."""

    def __init__(self, native_type):
        self.native_type = native_type


class Model:
    """Count NEW owners and actual registered frame slots, without a collector."""

    def __init__(self, source=SOURCE, *, fail_type=NULL, fail_move=False,
                 fail_delete=False, foreign_types=()):
        self.references = Counter()
        self.frames = set()
        self.frame_enters = 0
        self.error = None
        self.fail_type = fail_type
        self.fail_move = fail_move
        self.fail_delete = fail_delete
        self.moves = 0
        self.takes = 0
        self.real_subtypes = 0
        self.foreign_types = dict(foreign_types)
        self.namespace = dict(
            null=lambda: NULL, ptr_is_null=lambda value: value is NULL,
            ptr_eq=lambda lhs, rhs: lhs is rhs, cstr=lambda value: value,
            global_addr=lambda name: name,
            global_load_ptr=lambda name: None,
            stack_alloc=lambda size: {offset: NULL for offset in range(0, size, abi.C_POINTER_SIZE)},
            memset=self.memset, ptr_add=lambda slots, offset: (slots, offset),
            load_ptr=self.load, store_ptr=self.store,
            pcc_gc_frame_enter=self.enter, pcc_gc_frame_leave=self.leave,
            pcc_gc_store_root=self.store_root, pcc_gc_take_slot=self.take,
            pcc_gc_root_move=self.move,
            py_cleanup_one_root_preserving_exception=self.cleanup,
            py_str_new=lambda name, length: self.new(name),
            py_dict_get=lambda keywords, key: self.new(keywords[key]) if key in keywords else NULL,
            py_dict_del=self.delete,
            py_tuple_len=len, py_tuple_get=lambda bases, index: self.new(bases[index]),
            py_builtin_type_for_tag=lambda tag: self.new(type),
            py_type_builtin=self.actual_type,
            py_class_metaclass=lambda base: self.new(type(base))
                if isinstance(base, type) and type(base) is not type else NULL,
            _ptr_is_class=lambda obj: isinstance(obj, type),
            _value_is_class=lambda obj: int(isinstance(obj, (type, ForeignType))),
            _class_mro_holds=self.subtype,
            py_obj_issubclass_real=self.real_subtype,
            py_err_occurred=lambda: self.error is not None,
            py_runtime_error_if_unset=self.error_if_unset,
            py_exc_new=lambda kind, message: self.new(TypeError(message)),
            py_raise_owned=self.raise_owned, py_decref=self.drop,
        )
        load_functions(source, {"py_metaclass_for_bases"}, self.namespace)

    @staticmethod
    def position(block, offset):
        if isinstance(block, tuple):
            return block[0], block[1] + offset
        return block, offset

    def memset(self, slots, value, length):
        assert value == 0 and len(slots) * abi.C_POINTER_SIZE == length
        for slot in slots:
            slots[slot] = NULL

    def load(self, block, offset=0):
        slots, index = self.position(block, offset)
        return slots[index]

    def store(self, block, offset, value):
        slots, index = self.position(block, offset)
        assert id(slots) in self.frames and slots[index] is NULL
        slots[index] = value

    def enter(self, map_name, slots):
        assert map_name == "pcc_class_metaclass_selection_map" and len(slots) == 6
        assert all(value is NULL for value in slots.values())
        assert id(slots) not in self.frames
        self.frames.add(id(slots))
        self.frame_enters += 1

    def leave(self, slots):
        assert id(slots) in self.frames
        assert all(value is NULL for offset, value in slots.items() if offset != 0)
        self.frames.remove(id(slots))

    def new(self, value):
        self.references[id(value)] += 1
        return value

    def drop(self, value):
        if value is NULL:
            return
        self.references[id(value)] -= 1
        assert self.references[id(value)] >= 0, "owner released twice or never acquired"

    def store_root(self, slot, value):
        if value is not NULL:
            self.new(value)
        self.store(slot, 0, value)

    def cleanup(self, slot):
        slots, index = self.position(slot, 0)
        assert id(slots) in self.frames
        value, slots[index] = slots[index], NULL
        self.drop(value)

    def take(self, slot):
        slots, index = self.position(slot, 0)
        assert id(slots) not in self.frames and index == 0
        value, slots[index] = slots[index], NULL
        self.takes += 1
        return value

    def move(self, destination, source):
        dst, d = self.position(destination, 0)
        src, s = self.position(source, 0)
        assert id(dst) in self.frames and id(src) in self.frames
        assert (id(dst), d) != (id(src), s) and dst[d] is NULL
        if self.fail_move:
            return -4
        dst[d], src[s] = src[s], NULL
        self.moves += 1
        return 0

    def actual_type(self, value):
        if value is self.fail_type:
            self.error = RuntimeError("type provider failed")
            return NULL
        return self.new(self.foreign_types.get(id(value), type(value)))

    @staticmethod
    def subtype(derived, base):
        # PCC class-header access is permitted only for known native classes.
        assert isinstance(derived, type) and isinstance(base, type)
        return int(any(value is base for value in derived.__mro__))

    def real_subtype(self, derived, base):
        self.real_subtypes += 1
        if isinstance(derived, ForeignType):
            derived = derived.native_type
        if isinstance(base, ForeignType):
            base = base.native_type
        return self.subtype(derived, base)

    def delete(self, keywords, key):
        if self.fail_delete:
            self.error = RuntimeError("keyword deletion failed")
            return -1
        del keywords[key]
        return 0

    def error_if_unset(self, owner, message):
        if self.error is None:
            self.error = RuntimeError(message)
        return NULL

    def raise_owned(self, error):
        self.error = error
        self.drop(error)

    def select(self, bases, keywords):
        return self.namespace["py_metaclass_for_bases"](bases, keywords)

    def finish(self, result):
        if result is not NULL:
            self.drop(result)
        assert not self.frames
        assert self.takes == 1
        assert not any(self.references.values()), self.references


@pytest.mark.parametrize("case", (
    "empty", "empty-none-keywords", "factory", "derived", "ordinary",
    "explicit", "callable", "none-base", "int-base", "explicit-none",
))
def test_actual_base_types_choose_the_most_derived_owner(case):
    factory, more = Factory(), MoreFactory()
    class MetaMeta(type):
        def __subclasscheck__(self, other):
            raise AssertionError("metaclass selection must not invoke user hooks")
    class Meta(type, metaclass=MetaMeta):
        pass
    class MoreMeta(Meta):
        pass
    class A(metaclass=Meta):
        pass
    class B(metaclass=MoreMeta):
        pass
    class Oracle(A, B):
        pass
    assert type(Oracle) is MoreMeta
    function = lambda *args: args
    bases, keywords, expected = {
        "empty": ((), {}, type),
        "empty-none-keywords": ((), None, type),
        "factory": ((factory,), {}, Factory),
        "derived": ((factory, more), {}, MoreFactory),
        "ordinary": ((A, B), {}, MoreMeta),
        "explicit": ((factory,), {"metaclass": MoreFactory}, MoreFactory),
        "callable": ((factory, A), {"metaclass": function, "flag": 1}, function),
        "none-base": ((None,), {}, type(None)),
        "int-base": ((1,), {}, int),
        "explicit-none": ((factory, A), {"metaclass": None}, None),
    }[case]
    model = Model()
    result = model.select(bases, keywords)
    assert result is expected and model.error is None
    assert keywords == ({"flag": 1} if case == "callable" else
                        None if case == "empty-none-keywords" else {})
    assert model.frame_enters == 1
    assert model.moves == (1 if case in ("derived", "ordinary") else 0)
    model.finish(result)


@pytest.mark.parametrize("case", ("class-first", "instance-first", "explicit"))
def test_mixed_actual_base_types_conflict(case):
    factory = Factory()
    bases, keywords = {
        "class-first": ((object, factory), {}),
        "instance-first": ((factory, object), {}),
        "explicit": ((object,), {"metaclass": Factory}),
    }[case]
    model = Model()
    result = model.select(bases, keywords)
    assert result is NULL and type(model.error) is TypeError and str(model.error) == CONFLICT
    model.finish(result)


@pytest.mark.parametrize("failure", ("first-type", "later-type", "move", "delete"))
def test_selection_error_retires_every_owner_and_keeps_exception(failure):
    factory, more = Factory(), MoreFactory()
    kwargs = {"metaclass": Factory} if failure == "delete" else {}
    model = Model(fail_type={"first-type": factory, "later-type": more}.get(failure, NULL),
                  fail_move=failure == "move", fail_delete=failure == "delete")
    result = model.select((factory, more), kwargs)
    assert result is NULL and isinstance(model.error, RuntimeError)
    if failure in ("first-type", "later-type"):
        assert str(model.error) == "type provider failed"
    if failure == "delete":
        assert str(model.error) == "keyword deletion failed"
    model.finish(result)


def test_foreign_type_uses_real_no_hook_subtype_relation():
    base, more = Factory(), MoreFactory()
    token, derived_token = ForeignType(Factory), ForeignType(MoreFactory)
    model = Model(foreign_types=((id(base), token), (id(more), derived_token)))
    result = model.select((base, more), {})
    assert result is derived_token and model.real_subtypes == 2 and model.moves == 1
    model.finish(result)


@pytest.mark.parametrize("mutation", ("class-only", "duplicate-owner", "lost-error"))
def test_actual_source_mutations_are_rejected(tmp_path, mutation):
    source = SOURCE.read_text()
    previous = {
        "class-only": "py_type_builtin(_resolve_slot(slots, _META_BASE))",
        "duplicate-owner": "if pcc_gc_root_move(winner_slot, other_slot) != 0:\n                return -1",
        "lost-error": "if status != 0 or py_err_occurred() != 0:\n        _resolve_drop(slots, _META_WINNER)",
    }[mutation]
    changed = {
        "class-only": "py_builtin_type_for_tag(PY_TYPE_CLASS)",
        "duplicate-owner": "store_ptr(winner_slot, 0, load_ptr(other_slot, 0))",
        "lost-error": "if status != 0 or py_err_occurred() != 0:\n        pass",
    }[mutation]
    assert source.count(previous) == 1
    mutant = tmp_path / SOURCE.name
    mutant.write_text(source.replace(previous, changed))
    factory, more = Factory(), MoreFactory()
    model = Model(mutant)
    if mutation == "lost-error":
        result = model.select((factory, object), {})
        assert type(model.error) is TypeError
        with pytest.raises(AssertionError):
            assert result is NULL
        model.finish(result)
    elif mutation == "class-only":
        result = model.select((factory,), {})
        with pytest.raises(AssertionError):
            assert result is Factory
        model.finish(result)
    else:
        result = model.select((factory, more), {})
        with pytest.raises(AssertionError, match="owner released twice"):
            model.finish(result)


PROGRAM = r"""class Factory:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs

class MoreFactory(Factory):
    pass

class Pretender(Factory):
    @property
    def __class__(self):
        return object

class Expander:
    def __mro_entries__(self, bases):
        return (base,)

base = Factory()
more = MoreFactory()
pretender = Pretender()

def caught(label, error):
    if isinstance(error, TypeError):
        print(label, "TypeError", str(error))
    else:
        raise error

try:
    class Product(base):
        marker = 7
    print("factory", type(Product).__name__, len(Product.args), Product.args[0], Product.args[1][0] is base, Product.args[2]["marker"])
except TypeError as error:
    caught("factory", error)

try:
    class DerivedFactory(base, more):
        pass
    print("derived", type(DerivedFactory).__name__, len(DerivedFactory.args[1]))
except TypeError as error:
    caught("derived", error)

try:
    class PretendClass(pretender):
        pass
    print("real type", type(PretendClass).__name__)
except TypeError as error:
    caught("real type", error)

try:
    class Expanded(Expander()):
        marker = 9
    print("expanded", type(Expanded).__name__, Expanded.args[1][0] is base, type(Expanded.args[2]["__orig_bases__"][0]).__name__)
except TypeError as error:
    caught("expanded", error)

class Normal:
    pass

try:
    class MixedLeft(Normal, base):
        pass
    print("mixed left unexpectedly succeeds")
except TypeError as error:
    caught("mixed left", error)

try:
    class MixedRight(base, Normal):
        pass
    print("mixed right unexpectedly succeeds")
except TypeError as error:
    caught("mixed right", error)

try:
    class ExplicitClass(base, metaclass=MoreFactory):
        pass
    print("explicit class", type(ExplicitClass).__name__)
except TypeError as error:
    caught("explicit class", error)

try:
    class ExplicitConflict(Normal, metaclass=Factory):
        pass
    print("explicit conflict unexpectedly succeeds")
except TypeError as error:
    caught("explicit conflict", error)

def custom_factory(name, bases, namespace, flag):
    return (name, len(bases), namespace["marker"], flag)

class ExplicitCallable(base, Normal, metaclass=custom_factory, flag=True):
    marker = 11
print("explicit callable", ExplicitCallable)

class Meta(type):
    def __subclasscheck__(self, other):
        raise AssertionError("subclass hook must not run in metaclass selection")
class MoreMeta(Meta):
    pass
class A(metaclass=Meta):
    pass
class B(metaclass=MoreMeta):
    pass
class C(A, B):
    pass
print("ordinary meta", type(C) is MoreMeta)

tuple = 1
try:
    class Invalid(tuple):
        pass
    print("builtin unexpectedly succeeds")
except TypeError as error:
    caught("builtin", error)
"""
EXPECTED = """factory Factory 3 Product True 7
derived MoreFactory 2
real type Pretender
expanded Factory True Expander
mixed left TypeError metaclass conflict: the metaclass of a derived class must be a (non-strict) subclass of the metaclasses of all its bases
mixed right TypeError metaclass conflict: the metaclass of a derived class must be a (non-strict) subclass of the metaclasses of all its bases
explicit class MoreFactory
explicit conflict TypeError metaclass conflict: the metaclass of a derived class must be a (non-strict) subclass of the metaclasses of all its bases
explicit callable ('ExplicitCallable', 2, 11, True)
ordinary meta True
builtin TypeError int expected at most 2 arguments, got 3
"""


def test_first_base_metaclass_cpython_reference(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


@pytest.mark.integration
def test_first_base_metaclass_native(python_program_compiler, request,
                                     explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, EXPECTED, tmp_path, python_program_compiler,
                         mode, explicit_owned_runtime, capfd, provenance_probe='2')


# A known class *used* as a metaclass need not inherit type. In that case the
# static class constructor cannot substitute for __build_class__'s actual
# metaclass selection/call. This also checks the no-base case, where the call
# can validly return a nonclass value.
_FACTORY_DECLARATIONS = """class Factory:
    def __init__(self, name, bases, namespace):
        self.name = name
        self.bases = bases
        self.marker = namespace["marker"]
class Plain:
    pass
"""


def _actual_class_ir(source):
    from pcc.frontends.python import type_infer
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift

    typed = type_infer.infer_module(parse_and_lift(source, "metaclass.py", "metaclass"))
    return str(L1CodeGen(typed, ir_scaffold_mode="on").generate(typed))


@pytest.mark.parametrize("base", ("", "Plain, "), ids=("no-base", "static-base-conflict"))
def test_known_class_factory_uses_rooted_metaclass_call(base):
    import re

    text = _actual_class_ir(_FACTORY_DECLARATIONS +
                            "class Product(" + base + "metaclass=Factory):\n    marker = 7\n")
    # The ordinary class declarations still use the static layout path; only
    # the factory-produced binding must have the actual namespace call.
    ssa = r"%[\w.$-]+"
    symbols = ("py_metaclass_for_bases", "py_metaclass_prepare", "py_metaclass_call")
    assert len(re.findall(r"call [^\n]*@py_class_new\(", text)) == 2
    assert not re.search(r"call [^\n]*@py_class_set_metaclass\(", text)
    for symbol in symbols:
        assert len(re.findall(r"call [^\n]*@" + symbol + r"\(", text)) == 1
    body, = [body for body in re.findall(r"^define[^\n]*\{\n(.*?)^}", text, re.M | re.S)
             if re.search(r"call [^\n]*@py_metaclass_for_bases\(", body)]
    loads = dict(re.findall(r"^\s*(" + ssa + r") = load ptr, ptr (" + ssa + r")$", body, re.M))
    lines = body.splitlines()
    calls = {}
    stores = []
    literals = {name: bytes.fromhex(encoded.replace("\\", "")).rstrip(b"\0").decode("utf-8", errors="replace")
                for name, encoded in re.findall(
                    r'^(@[\w.$-]+) = [^\n]* c"((?:\\[0-9a-fA-F]{2})+)"', text, re.M)}
    for index, line in enumerate(lines):
        match = re.fullmatch(r"\s*(" + ssa + r") = call ptr \([^)]*\) @(" +
                             "|".join(symbols) + r")\((.*?)\)", line)
        if match:
            result, symbol, operands = match.groups()
            roots = tuple(loads[x] if x != "null" else None
                          for x in re.findall(r"ptr (" + ssa + r"|null)", operands))
            stored = re.fullmatch(r"\s*store ptr " + re.escape(result) + r", ptr (" + ssa + r")",
                                  lines[index + 1])
            assert stored, "NEW result must immediately enter its registered owner"
            owner = stored.group(1)
            assert re.search(r"call [^\n]*@pcc_gc_frame_enter_lifo_local\([^\n]*ptr " +
                             re.escape(owner) + r"\)", "\n".join(lines[:index]))
            calls[symbol] = (index, roots, owner)
        setitem = re.search(r"call i64 \([^)]*\) @py_obj_setitem\((.*?)\)", line)
        if setitem:
            args = re.findall(r"ptr (" + ssa + r")", setitem.group(1))
            if len(args) != 3 or not all(x in loads for x in args):
                continue
            target, key, value = (loads[x] for x in args)
            keys = re.findall(r"store ptr (@[\w.$-]+), ptr " + re.escape(key) + r"$",
                              "\n".join(lines[:index]), re.M)
            if keys and keys[-1] in literals:
                stores.append((index, target, literals[keys[-1]], value))
    selected_at, select_args, meta = calls["py_metaclass_for_bases"]
    prepared_at, prepare_args, namespace = calls["py_metaclass_prepare"]
    final_at, call_args, _ = calls["py_metaclass_call"]
    assert len(call_args) == 6
    m, name, bases, ns, keywords, _cell = call_args
    assert (m, ns) == (meta, namespace)
    assert select_args == (bases, keywords)
    assert prepare_args == (meta, name, bases, keywords)
    assert selected_at < prepared_at < final_at
    before_select = "\n".join(lines[:selected_at])
    # Check that the exact supplied Factory, not type or a declaration's
    # inferred metaclass, was placed in the keyword dict selected at runtime.
    factory, = re.findall(r"@pcc_gc_root_copy\(ptr (" + ssa +
                           r"), ptr @\.class\.metaclass\.Factory\)", before_select)
    keyword_writes = re.findall(r"@py_dict_set\(ptr (" + ssa + r"), ptr (@[\w.$-]+), ptr (" +
                                ssa + r")\)", before_select)
    assert [(loads[owner], literals[key], loads[value]) for owner, key, value in keyword_writes] == [
        (keywords, "metaclass", factory)]
    if base:
        item, = re.findall(r"@pcc_gc_root_copy\(ptr (" + ssa +
                             r"), ptr @\.class\.metaclass\.Plain\)", before_select)
        array, = re.findall(r"@py_tuple_from_owned_roots\(ptr (" + ssa +
                              r"), i64 1, ptr " + re.escape(bases) + r"\)", before_select)
        item_slot, = re.findall(r"(" + ssa + r") = getelementptr \[1 x ptr\], ptr " +
                                 re.escape(array) + r", i32 0, i32 0", before_select)
        assert "store ptr " + item + ", ptr " + item_slot in before_select
    else:
        empty_list, = re.findall(r"(" + ssa + r") = call ptr \(i64\) @py_list_new\(i64 0\)", before_select)
        empty_owner, = re.findall(r"store ptr " + re.escape(empty_list) + r", ptr (" + ssa + r")",
                                   before_select)
        result, empty_value = re.search(r"(" + ssa + r") = call ptr \(ptr\) @py_tuple_from_list\(ptr (" +
                                        ssa + r")\)", before_select).groups()
        assert loads[empty_value] == empty_owner
        assert "store ptr " + result + ", ptr " + bases in before_select
    assert {"__module__", "__qualname__", "marker"} <= {
        name for at, target, name, _value in stores if prepared_at < at < final_at and target == namespace
    }


def test_known_type_subclass_keeps_static_metaclass_route():
    import re

    text = _actual_class_ir("""class Meta(type):
    pass
class Product(metaclass=Meta):
    marker = 7
""")
    assert len(re.findall(r"call [^\n]*@py_class_new\(", text)) == 2
    assert len(re.findall(r"call [^\n]*@py_class_set_metaclass\(", text)) == 1
    assert not re.search(r"call [^\n]*@py_metaclass_for_bases\(", text)


FACTORY_PROGRAM = _FACTORY_DECLARATIONS + """
events = []
def record(label):
    events.append(label)
    return 7

class Made(metaclass=Factory):
    marker = record("made body")
print(isinstance(Made, Factory), Made.name, Made.bases, Made.marker)
try:
    class Rejected(Plain, metaclass=Factory):
        marker = record("rejected body")
except TypeError as error:
    print(str(error))
print(events)
"""
FACTORY_EXPECTED = "True Made () 7\n" + CONFLICT + "\n['made body']\n"


def test_class_factory_cpython_reference(tmp_path):
    assert_reference_program(FACTORY_PROGRAM, FACTORY_EXPECTED, tmp_path)


@pytest.mark.integration
def test_known_class_factory_native(python_program_compiler, request,
                                    explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(FACTORY_PROGRAM, FACTORY_EXPECTED, tmp_path,
                         python_program_compiler, mode, explicit_owned_runtime, capfd,
                         provenance_probe='2')
