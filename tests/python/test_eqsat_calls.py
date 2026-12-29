"""Python calls, https://docs.python.org/3.15/reference/expressions.html#calls."""

from pathlib import Path

import pytest

from pcc.ir.eqsat import calls
from pcc.proof import eqsat_call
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
    assert "@py_call_merge_kwargs_for_call(" in declined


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
    assert "@py_call_merge_kwargs_for_call(" in body
