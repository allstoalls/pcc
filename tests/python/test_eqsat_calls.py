"""Python calls, https://docs.python.org/3.15/reference/expressions.html#calls."""

from pathlib import Path

import pytest

from pcc.ir.eqsat import calls
from pcc.proof import eqsat_allocator, eqsat_call, selected_binary
from tests.python.test_shared_call_binding import _emit, _function


def test_each_packing_shape_reconstructs_the_words_in_runtime_order():
    for n in range(9):
        for k in range(1, 10):
            for merged in (True, False):
                plan = calls.keyword_plan(n, k, merged=merged)
                if n + k > 8:
                    assert plan is None
                else:
                    assert plan == calls.KeywordPlan(tuple(range(n + 2 * k)), n + 256 * k)


def test_allocator_order_is_checked_even_on_cache_hits(monkeypatch):
    for n in range(1, 9):
        assert calls.positional_order(n) == tuple(range(n))
    for n in (0, 9, False, True):
        assert calls.positional_order(n) is None
    for order, count in [((1, 0), 2), ((0, 1), 1), ((0, 0), 2), ((False, True), 2), ((0, 1), True)]:
        monkeypatch.setattr(calls, "_search", lambda *args: calls.KeywordPlan(order, count))
        assert calls.positional_order(2) is None


def test_real_numeric_allocators_use_roots_after_lookup_only_with_a_proof(monkeypatch):
    text = Path("benchmarks/python/features/classes.py").read_text()
    program = text[text.index("class Increment(int):"):text.index("class Word(bytes):")]
    selected = _emit(program)
    monkeypatch.setattr(eqsat_allocator, "accepts", lambda *args: False)
    rejected = _emit(program)
    for owner in ("Increment", "HalfStep"):
        symbol = "user_binding_" + owner + "___new__"
        body = _function(selected, symbol)
        assert body.index("@py_super_new_lookup_slots(") < body.index("@py_obj_call_vector_borrowed_roots(")
        assert "@py_tuple_from_owned_roots(" not in body
        packed = _function(rejected, symbol)
        assert packed.index("@py_super_new_lookup_slots(") < packed.index("@py_tuple_from_owned_roots(")
        assert "@py_obj_call_slots(" in packed
    outer = _function(selected, "user_binding_number_subclasses")
    assert sum("ctor.number.invoke.borrowed.roots" in line and " = call " in line
               for line in outer.splitlines()) == 2
    assert "@py_tuple_from_owned_roots(" not in outer
    assert "@py_obj_call_slots(" not in outer
    packed = _function(rejected, "user_binding_number_subclasses")
    assert packed.count("@py_tuple_from_owned_roots(") == 2
    assert packed.count("@py_obj_call_slots(") == 2


@pytest.mark.parametrize(("arguments", "entry"), [
    ("value=x", "keywords_borrowed_roots"), ("*x", "unpacked_roots"), ("**x", "unpacked_roots"),
    ("x, x", "vector_borrowed_roots"),
])
def test_numeric_constructor_does_not_bypass_the_general_binder(arguments, entry):
    source = f"""class Amount(float):
    def __new__(cls, value):
        return super().__new__(cls, value)
def call(x):
    return Amount({arguments})
"""
    body = _function(_emit(source), "user_binding_call")
    assert "ctor.number.invoke.borrowed.roots" not in body
    assert f"@py_obj_call_{entry}(" in body


@pytest.mark.parametrize("operands", ["cls, *xs", "cls, value, base=10", "cls, value, **kw"])
def test_allocators_with_unpacking_or_keywords_retain_the_binder(operands):
    code = ("class N(int):\n    def __new__(cls, value, xs, kw):\n"
            f"        return super().__new__({operands})\n")
    body = _function(_emit(code), "user_binding_N___new__")
    assert "@py_super_new_lookup_slots(" in body
    assert "super.new.invoke.borrowed.roots" not in body
    assert "@py_obj_call_slots(" in body


def test_container_binary_search_needs_both_the_operator_and_the_order(monkeypatch):
    for op in (0, 1):
        assert calls.container_order(op) == (0, 1)
    for op in (-1, 2, False, True):
        assert calls.container_order(op) is None
    for plan in (None, (1, (0, 1)), (False, (0, 1)), (0, (False, True)),
                 (0, (1, 0)), (0, (0, 0)), (0, (0,)), (0, (0, 1, 2))):
        monkeypatch.setattr(calls, "_container_search", lambda op: plan)
        assert calls.container_order(0) is None


def test_container_operators_in_the_real_workload_require_a_checked_plan(monkeypatch):
    from tests.python.test_slot_call_subscript_producers import _assert_immediate_publication

    text = Path("benchmarks/python/features/classes.py").read_text()
    program = text[text.index("class Scores(list):"):text.index("class ImportedChild(")]
    body = _function(_emit(program), "user_binding_container_bases")
    monkeypatch.setattr(selected_binary, "accepts_container", lambda *args: False)
    rejected = _function(_emit(program), "user_binding_container_bases")
    for symbol, ordinary, count in (("py_obj_add_list_rhs", "py_obj_add", 1),
                                    ("py_obj_or_set_rhs", "py_obj_or", 2)):
        _assert_immediate_publication(body, symbol)
        assert body.count("@" + symbol + "(") == count
        assert "@" + symbol + "(" not in rejected
        assert rejected.count("@" + ordinary + "(") == body.count("@" + ordinary + "(") + count


def test_nonliteral_and_augmented_container_operators_keep_their_protocol():
    code = """class Bag(set): pass
class Row(list): pass
def probe(items):
    left = Bag()
    right = Row()
    left |= {4}
    right += [4]
    return left | items, right + items
"""
    body = _function(_emit(code))
    assert "@py_obj_or_set_rhs(" not in body
    assert "@py_obj_add_list_rhs(" not in body
    assert "@py_obj_or(" in body and "@py_obj_add(" in body


def test_mutable_container_constructors_consume_only_the_checked_plan(monkeypatch):
    text = Path("benchmarks/python/features/classes.py").read_text()
    program = text[text.index("class Scores(list):"):text.index("class ImportedChild(")]
    body = _function(_emit(program), "user_binding_container_bases")
    assert sum("ctor.container.invoke.borrowed.roots" in line and " = call " in line
               for line in body.splitlines()) == 2
    # FrozenTags keeps its allocator, which takes the root of the value too.
    assert body.count("@py_obj_call_value_roots(") == 1
    assert "@py_tuple_from_owned_roots(" not in body and "@py_obj_call_slots(" not in body
    monkeypatch.setattr(eqsat_allocator, "accepts", lambda *args: False)
    ordinary = _function(_emit(program), "user_binding_container_bases")
    assert "ctor.container.invoke.borrowed.roots" not in ordinary
    assert ordinary.count("@py_tuple_from_owned_roots(") == ordinary.count("@py_obj_call_slots(") == 2
    assert ordinary.count("@py_obj_call_value_roots(") == 1


@pytest.mark.parametrize(("operands", "entry"), [
    ("*xs", "unpacked_roots"), ("xs, base=10", "slots"), ("**kw", "unpacked_roots"), ("xs, kw", "vector_borrowed_roots"),
])
def test_container_construction_leaves_unproved_calls_to_the_binder(operands, entry):
    code = ("class Bag(set): pass\n"
            f"def probe(xs, kw): return Bag({operands})\n")
    body = _function(_emit(code))
    assert "ctor.container.invoke.borrowed.roots" not in body
    assert f"@py_obj_call_{entry}(" in body


def test_an_incorrect_search_result_is_rejected(monkeypatch):
    monkeypatch.setattr(calls, "_search", lambda *args: calls.KeywordPlan((0, 2, 1), 257))
    assert calls.keyword_plan(1, 1, merged=True) is None


def test_actual_keyword_benchmark_elides_private_containers_only_with_proof(monkeypatch):
    source = Path("benchmarks/python/features/classes.py").read_text()
    program = source[source.index("class Methods:"):source.index("class Prepared:")]
    before = _function(_emit(program), "user_binding_keyword_methods")
    assert before.count("@py_obj_call_keywords_borrowed_roots(") == 3
    for call in ("py_tuple_from_owned_roots", "py_dict_new", "py_call_merge_kwargs_for_call"):
        assert "@" + call + "(" not in before
    monkeypatch.setattr(eqsat_call, "accepts", lambda *args: False)
    declined = _function(_emit(program), "user_binding_keyword_methods")
    assert declined.count("@py_obj_call_keywords_borrowed_roots(") == 2
    assert declined.count("@py_obj_call_unpacked_roots(") == 1


def test_keyword_super_uses_live_lookup_before_values_and_keeps_the_receiver():
    source = """def mark(x):
    return x
def probe(cls, obj, x):
    return super(cls, obj).read(x, scale=mark(x))
"""
    body = _function(_emit(source))
    lookup = body.index("@py_super_method(")
    assert lookup < body.index("@user_binding_mark(") < body.index("@py_obj_call_keywords_borrowed_roots(")
    assert "@py_super_new(" not in body
    assert "@py_tuple_new(" not in body and "@py_dict_new(" not in body
    assert "super.self" in body


@pytest.mark.parametrize("operand", [
    '**mapping', '**{key: x}', '**{"x": x, "x": key}', '**{1: x}',
    '**{"x": x}, **mapping', 'x=key, **{"x": x}', '**{"**": x}',
    '**{"a": x, "b": x, "c": x, "d": x, "e": x, "f": x, "g": x, "h": x, "i": x}',
])
def test_unproved_mappings_retain_their_protocol(operand):
    text = _emit(f"def probe(fn, mapping, key, x):\n    return fn({operand})\n")
    body = _function(text)
    assert "@py_obj_call_keywords_borrowed_roots(" not in body
    assert "@py_obj_call_unpacked_roots(" in body


def test_only_the_first_mapping_can_replace_its_empty_accumulator(monkeypatch):
    from tests.owned_ir_validation import verify_ir_text

    def emitted(arguments):
        text = _emit(f"def probe(fn, a, b):\n    return fn({arguments})\n")
        verify_ir_text(text)
        return _function(text)

    merge = "@py_call_merge_kwargs_for_call("
    assert calls.first_merge_order(False) == (1, 0)
    assert calls.first_merge_order(True) == (2, 0, 1)
    # The value of ``b()`` can change ``a``, so the keywords are merged in place.
    body = emitted("**a, **b()")
    assert body.count(merge) == 2 and body.count(merge + "ptr null,") == 1
    assert body.count("@pcc_gc_root_move(") == 1
    assert "@py_dict_new(" not in body
    assert merge + "ptr null," not in emitted("x=1, **a, **b()")
    monkeypatch.setattr(calls, "_merge_order", lambda n: (2, 1, 0))
    rejected = emitted("**a, **b()")
    assert merge + "ptr null," not in rejected
    assert "@py_dict_new(" in rejected and "@pcc_gc_root_move(" in rejected


def test_super_and_ordinary_calls_leave_the_iteration_to_the_call():
    text = _emit("""class Base:
    def target(self, x, *, key=0):
        return x + key
class Child(Base):
    def relay(self, args, kwargs):
        return super().target(*args, **kwargs)
def probe(fn, args, kwargs):
    return fn(*args, **kwargs)
""")
    for name in ("user_binding_Child_relay", "user_binding_probe"):
        # It merges the mapping first and iterates the only star after that.
        body = _function(text, name)
        assert body.count("@py_obj_call_unpacked_roots(") == 1
        for call in ("py_call_hold_star", "py_tuple_loop_source", "py_call_merge_kwargs_for_call", "py_dict_new"):
            assert "@" + call + "(" not in body
