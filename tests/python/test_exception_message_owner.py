"""Builtin exception constructor keywords and the positional producer's
ownership, in real emitted IR.

Real emitted IR must parse and verify before either positive contracts or
single-mechanism negative controls run. A keyword, ``msg`` included, is no
message: CPython's ValueError takes none, so the call goes to the runtime
class call, which checks it, with the keyword's value in an owned operand
root; the retired message-keyword producer no longer appears. Native execution and
the untested tuple/streaming consumer lanes are not qualified here.
"""
from __future__ import annotations

import re

import pytest

from test_exception_constructor_owned_result import _body, _emit, _producer_contract
from test_exception_constructor_temporary_owner import _published_producer
from test_exception_module_live_callee import (
    _calls,
    _must_precede,
    _position,
    _reaches,
    _roots,
)


def _lent_value(roots, call):
    """The store that gives ``call`` the address of its keyword's value."""
    sources = roots.slot(roots.args(call[2])[2])
    stores = [row for row in roots.rows if row[2].kind == "store" and roots.slot(row[2].data[3]) == sources]
    assert len(stores) == 1, "the call needs the address of the keyword's value"
    return stores[0]


def _keyword_route_contract(module):
    roots = _roots(module)
    calls = _calls(roots, "py_obj_call_keywords_borrowed_roots")
    assert len(calls) == 1, "keywords must reach the runtime class call"
    call = calls[0]
    assert roots.args(call[2])[3] == str(1 << 8), "one keyword and no positional argument"
    lent = _lent_value(roots, call)
    _must_precede(roots, _position(lent), _position(call))
    value = roots.slot(lent[2].data[1])
    roots.require_owning(value, allow_lifo=True)
    for name in ("py_dict_new", "py_str_utf8", "py_exc_new", "py_exc_new_with_value"):
        assert not _calls(roots, name), "the retired message-keyword producer remains: " + name
    # The root protects the value until the class call has read it.
    for block, index, ins in roots.rows:
        retired = []
        if roots.called(ins, "pcc_gc_store_root") and roots.args(ins)[1] == "null":
            retired.append(roots.slot(roots.args(ins)[0]))
        elif any(roots.called(ins, "py_cleanup_" + count + "_root" + ("" if count == "one" else "s")
                              + "_preserving_exception")
                 for count in ("one", "two", "three", "four", "five")):
            retired.extend(roots.slot(arg) for arg in roots.args(ins))
        if value in retired:
            assert not _reaches(roots, (block.name, index + 1), _position(call)), (
                "keyword owner retired before the class call"
            )
    return roots, call


@pytest.mark.parametrize("parameter", ("value", "value: str"))
def test_message_keyword_is_checked_by_the_runtime_class_call(tmp_path, monkeypatch, parameter):
    source = ("def consume(first, second=None):\n    return first\n"
              "def make_value(" + parameter + "):\n    return consume(ValueError(msg=[value]))\n")
    namespace = {}
    exec(source, namespace)
    with pytest.raises(TypeError, match="takes no keyword arguments"):
        namespace["make_value"]("message")
    module, _ = _emit(tmp_path, monkeypatch, source)
    _keyword_route_contract(module)


def test_keyword_route_contract_rejects_owner_retired_before_call(tmp_path, monkeypatch):
    # The owning root keeps the keyword's value alive into the class call:
    # clearing it just before the call must fail the contract.
    from tests.owned_ir_validation import verify_ir_text

    source = ("def consume(first, second=None):\n    return first\n"
              "def make_value(value: str):\n    return consume(ValueError(msg=[value]))\n")
    module, text = _emit(tmp_path, monkeypatch, source)
    _, call = _keyword_route_contract(module)
    roots = _roots(module)
    slot = _lent_value(roots, call)[2].data[1]
    lines = [line for line in _body(text).splitlines() if "@py_obj_call_keywords_borrowed_roots(" in line]
    assert len(lines) == 1
    damaged = text.replace(lines[0], "  call void (ptr, ptr) @pcc_gc_store_root(ptr %" + slot
                           + ", ptr null)\n" + lines[0], 1)
    verified = verify_ir_text(damaged)
    with pytest.raises(AssertionError, match="keyword owner retired before the class call"):
        _keyword_route_contract(verified)


@pytest.mark.parametrize("mutation", ("publication", "tls-edge", "direct-argument", "premature-unpin", "duplicate-input-release"))
def test_direct_constructor_oracle_rejects_valid_ir_mutations(tmp_path, monkeypatch, mutation):
    from tests.owned_ir_validation import verify_ir_text

    source = ("def consume(first, second=None):\n    return first\n"
              "def make_value(value):\n    return consume(ValueError(value))\n")
    module, text = _emit(tmp_path, monkeypatch, source)
    _producer_contract(module, "py_exc_new_with_value", True)
    roots = _roots(module)
    outer, output = _published_producer(roots, "py_exc_new_with_value", 2)
    body = _body(text)
    if mutation == "publication":
        publish = outer[0].instructions[outer[1] + 1]
        before = "store ptr %" + outer[2].data[0] + ", ptr %" + publish.data[3]
        after = "store ptr null, ptr %" + publish.data[3]
        diagnostic = "constructor NEW result must be published"
    elif mutation == "direct-argument":
        call = _calls(roots, "user_exception_owner_consume")[0][2]
        before = "@user_exception_owner_consume(ptr %" + roots.args(call)[0] + ","
        after = "@user_exception_owner_consume(ptr null,"
        diagnostic = "original direct consumer must receive"
    elif mutation == "premature-unpin":
        consumer = _calls(roots, "user_exception_owner_consume")[0][2]
        value = roots.args(consumer)[0]
        lines = [line for line in body.splitlines() if "@user_exception_owner_consume(" in line]
        assert len(lines) == 1
        before = lines[0]
        after = "  call void (ptr) @pcc_gc_unpin(ptr %" + value + ")\n" + before
        diagnostic = "direct argument must not be pinned"
    elif mutation == "duplicate-input-release":
        consumer = _calls(roots, "user_exception_owner_consume")[0]
        value = roots.args(consumer[2])[0]
        releases = [row for row in _calls(roots, "pcc_gc_release_known")
                    if roots.args(row[2]) == [value]
                    and _reaches(roots, (consumer[0].name, consumer[1] + 1), _position(row))]
        assert len(releases) == 1
        label = "\n" + releases[0][0].name + ":\n"
        start = body.index(label)
        end = body.index("\n\n", start + len(label))
        before = body[start:end]
        call = "call void (ptr) @pcc_gc_release_known(ptr %" + value + ")"
        assert before.count(call) == 1
        after = before.replace(call, call + "\n  " + call, 1)
        diagnostic = "direct argument owner must be released exactly once"
    else:
        take = [row for row in _calls(roots, "pcc_gc_take_slot")
                if roots.slot(roots.args(row[2])[0]) == output][0]
        checks = [row for row in _calls(roots, "py_err_occurred")
                  if _reaches(roots, (outer[0].name, outer[1] + 2), _position(row))
                  and _reaches(roots, (row[0].name, row[1] + 1), _position(take))]
        assert len(checks) == 1
        branch = checks[0][0].terminator
        condition, error, normal = branch.data
        before = f"br i1 %{condition}, label %{error}, label %{normal}"
        after = f"br i1 %{condition}, label %{normal}, label %{error}"
        diagnostic = "TLS error cannot transfer a result"
    assert body.count(before) == 1
    damaged = text.replace(body, body.replace(before, after, 1), 1)
    # Parse and verify happen outside pytest.raises: syntax/SSA/CFG failures
    # cannot be counted as a semantic negative control.
    verified = verify_ir_text(damaged)
    with pytest.raises(AssertionError, match=re.escape(diagnostic)):
        _producer_contract(verified, "py_exc_new_with_value", True)
