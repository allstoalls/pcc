"""The raw address that a word of unknown type holds.

Outside the runtime an address is an ``int``. A value without a static type is
one word: a small int ``a`` as ``2 * a + 1``, or a pointer to an object, which
is even. ``UnsafeIntrinsicMixin._unsafe_address_arg`` lowers an address operand
of that kind to ``decoded``.

``boxed`` and ``pointer`` say that the operation then reaches the address that
the value stands for. ``unconverted`` says that the word itself never is that
address, so an operation that omits the conversion is wrong for every address.
``bare`` says why an odd address cannot travel as a bare word.

The model has no word size: that a tagged address fits in 63 bits and that
objects are even are premises. The test runs the instructions that pcc emits
against ``decoded``.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.numbers import division_unique
from pcc.proof.prelude import Both, Eq, Refl
from pcc.proof.runtime import Bool, Nat, linear, rewrite


def tagged(address: Nat) -> Nat:
    return 2 * address + 1


def odd(word: Nat) -> Bool:
    return word % 2 == 1


def decoded(word: Nat) -> Nat:
    if odd(word):
        return word // 2
    return word


def boxed(address: Nat) -> Eq[decoded(tagged(address)), address]:
    """A tagged small int stands for its value."""
    match division_unique(tagged(address), 2, address, 1, Refl(), Refl(), Refl()):
        case Both(half, rest):
            return rewrite(rest, half)


def pointer(word: Nat, even: Eq[odd(word), False]) -> Eq[decoded(word), word]:
    """The address of an object stands for itself."""
    return rewrite(even, Refl())


def unconverted(address: Nat) -> Eq[address < tagged(address), True]:
    """The word of a tagged address lies above that address."""
    return linear()


def bare(word: Nat, bit: Eq[odd(word), True]) -> Eq[decoded(word) < word, True]:
    """An odd address that is not tagged is read as another one."""
    return rewrite(bit, linear(nat_eq_true(word % 2, 1, bit)))
