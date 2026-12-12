from types import SimpleNamespace
import pytest
from pcc.frontends.rust.semantics import Checker


def test_declaration_scope_nested_exception_restores_exact_previous_value():
    checker = object.__new__(Checker)
    original = {"'outer"}
    checker.signature_lifetimes = original
    first = SimpleNamespace(lifetime_parameters=[SimpleNamespace(text="'a")])
    second = SimpleNamespace(lifetime_parameters=[SimpleNamespace(text="'b")])
    with pytest.raises(ValueError, match="body"):
        with checker.declaration_lifetimes(first):
            assert checker.signature_lifetimes == {"'a"}
            with checker.declaration_lifetimes(second):
                assert checker.signature_lifetimes == {"'b"}
                raise ValueError("body")
    assert checker.signature_lifetimes is original


def test_constant_scope_nested_exception_restores_depth_without_suppression():
    checker = object.__new__(Checker)
    checker.const_evaluation = 1
    with pytest.raises(ValueError, match="body"):
        with checker.constant_evaluation():
            assert checker.const_evaluation == 2
            with checker.constant_evaluation():
                assert checker.const_evaluation == 3
                raise ValueError("body")
    assert checker.const_evaluation == 1
