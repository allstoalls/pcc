"""Exact per-function executable-type memo: first checks remain authoritative."""

from __future__ import annotations

import pytest

from pcc.backend import BackendUnavailable
from pcc.backend import self_backend_verify as verify
from pcc.backend.self_backend_ir import TypeDesc
from pcc.backend.self_backend_kernel import (
    TYPE_KIND_ARRAY,
    get_indexed_function_kernel,
)
from pcc.backend.self_backend_parse import parse_self_backend_module

FP80 = TypeDesc("fp", width=80)
# No frontend passes a bare array of one fp80, and the backend has no ABI for
# it. The scalar and a record around it are executable x86-64 Linux values.
STORAGE_ONLY = TypeDesc("array", count=1, elem=FP80)


def _function(body=None):
    source = body or (
        "define i64 @f(i64 %x) {\n"
        "entry:\n  %a = add i64 %x, 1\n"
        "  %b = add i64 %a, %x\n  ret i64 %b\n}\n"
    )
    module = parse_self_backend_module(
        'target triple = "x86_64-unknown-linux-gnu"\n' + source
    )
    func = module.functions[0]
    return func, get_indexed_function_kernel(func)


def test_memo_checks_first_use_and_appended_types_then_retires():
    func, kernel = _function()
    assert verify._owned_executable_type_memo(func, kernel)
    existing = kernel.intern_type(func.ret_type)
    kernel._verifier_executable_type_mask = 0
    try:
        verify._require_executable_type_id(func, kernel, existing, "first")
        assert kernel._verifier_executable_type_mask & (1 << existing)
        verify._require_executable_type_id(func, kernel, existing, "repeat")
        appended = kernel.intern_type(TypeDesc("int", width=17))
        assert not (kernel._verifier_executable_type_mask & (1 << appended))
        verify._require_executable_type_id(func, kernel, appended, "new type")
        assert kernel._verifier_executable_type_mask & (1 << appended)
        scalar = kernel.intern_type(FP80)
        verify._require_executable_type_id(func, kernel, scalar, "extended scalar")
        assert kernel._verifier_executable_type_mask & (1 << scalar)
        storage = kernel.intern_type(STORAGE_ONLY)
        with pytest.raises(BackendUnavailable, match="unsupported-value-type.*x86_fp80"):
            verify._require_executable_type_id(func, kernel, storage, "new storage type")
        assert not (kernel._verifier_executable_type_mask & (1 << storage))
    finally:
        kernel._verifier_executable_type_mask = -1
    verify.verify_parsed_function(func)
    assert kernel._verifier_executable_type_mask == -1


def test_large_type_id_keeps_canonical_check_without_mask_overflow():
    func, kernel = _function()
    assert verify._owned_executable_type_memo(func, kernel)
    kernel._verifier_executable_type_mask = 0
    try:
        for width in range(100, 170):
            kernel.intern_type(TypeDesc("int", width=width))
        storage = kernel.intern_type(STORAGE_ONLY)
        assert storage >= 63
        with pytest.raises(BackendUnavailable, match="unsupported-value-type"):
            verify._require_executable_type_id(func, kernel, storage, "large storage id")
        assert kernel._verifier_executable_type_mask == 0
    finally:
        kernel._verifier_executable_type_mask = -1


def test_failed_verification_does_not_retain_old_type_facts():
    func, kernel = _function()
    verify.verify_parsed_function(func)
    assert kernel._verifier_executable_type_mask == -1
    type_id = kernel.intern_type(func.ret_type)
    element = kernel.intern_type(FP80)
    # Test-only mutation between two public verification calls: a stale
    # positive fact must not admit an aggregate without an ABI class.
    kernel.type_scalars.set_unchecked(type_id * 12, TYPE_KIND_ARRAY)
    kernel.type_scalars.set_unchecked(type_id * 12 + 3, element)
    with pytest.raises(BackendUnavailable, match="unsupported-value-type.*return ABI"):
        verify.verify_parsed_function(func)
    assert kernel._verifier_executable_type_mask == -1


def test_replaced_checker_keeps_direct_callback_order(monkeypatch):
    func, kernel = _function()
    original = verify._storage_only_float_type_id
    calls = []

    def custom(owner, type_id):
        calls.append(type_id)
        return original(owner, type_id)

    monkeypatch.setattr(verify, "_storage_only_float_type_id", custom)
    assert not verify._owned_executable_type_memo(func, kernel)
    verify.verify_parsed_function(func)
    assert len(calls) > len(set(calls))
    assert kernel._verifier_executable_type_mask == -1


def test_exact_kernel_type_accessor_replacement_disables_memo(monkeypatch):
    func, kernel = _function()
    cls = type(kernel)
    original = cls.type_header
    calls = []

    def custom(owner, type_id):
        calls.append(type_id)
        return original(owner, type_id)

    monkeypatch.setattr(cls, "type_header", custom)
    assert not verify._owned_executable_type_memo(func, kernel)
    verify.verify_parsed_function(func)
    assert calls
    assert kernel._verifier_executable_type_mask == -1
