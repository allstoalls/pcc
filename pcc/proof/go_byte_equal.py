"""Value equivalence and conditional owner nonretention of exact byte Equal."""
from __future__ import annotations
from pcc.proof.go_byte_compare_source import Pair, borrowed_compare, retired, roots
from pcc.proof.go_byte_equal_source import compare_value, compare_returns_zero, string_bytes_equal
from pcc.proof.prelude import Cons, Eq, List, Nil, Refl
from pcc.proof.runtime import Bool, Nat


def equal_fusion(a: List[Nat], b: List[Nat]) -> Eq[
        compare_returns_zero(compare_value(a,b)), string_bytes_equal(a,b)]:
    match a, b:
        case Nil(), Nil():
            return Refl()
        case Nil(), Cons(_, _):
            return Refl()
        case Cons(_, _), Nil():
            return Refl()
        case Cons(x, xs), Cons(y, ys):
            match x == y, x < y:
                case True, True:
                    return equal_fusion(xs,ys)
                case True, False:
                    return equal_fusion(xs,ys)
                case False, True:
                    return Refl()
                case False, False:
                    return Refl()


def nil_equals_empty() -> Eq[compare_returns_zero(compare_value(Nil(),Nil())),True]:
    return Refl()


def equal_preserves_roots(base: Nat, left: Bool, right: Bool) -> Eq[
        roots(borrowed_compare(Pair(base,left,right))),roots(Pair(base,left,right))]:
    return Refl()


def equal_retires_pair(base: Nat, left: Bool, right: Bool) -> Eq[
        roots(retired(borrowed_compare(Pair(base,left,right)))),base]:
    return Refl()
