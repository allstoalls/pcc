"""What the checked fragment needs at run time.

These names are primitives of the logic.  The checker knows what they mean and
never reads this file; Python needs the definitions below so that a checked
module is also an ordinary importable, runnable module.

==============  ==========================  =================================
name            in the logic                when the module runs
==============  ==========================  =================================
``Type``        the universe of types       a subscriptable placeholder
``Type1``       the universe above it       a subscriptable placeholder
``Type[u]``     the universe at level u     a subscriptable placeholder
``Level``       marks a level parameter     a placeholder
``Pi``, ``Fn``  function types              subscriptable placeholders
``Implicit``    marks an implicit family    a subscriptable placeholder
                parameter
``Data``        base of inductive families  a base class
``Nat``         zero and successor          ``int`` (non-negative)
``Int``         ``nonneg`` or ``negsuc``    ``int``
``nonneg``      a natural number as an      its argument; ``case nonneg(n)``
                integer                     matches ``n >= 0``
``negsuc``      ``-n - 1`` for a natural    ``-n - 1``; ``case negsuc(_)``
                number ``n``                matches a negative number
``Bool``        false and true              ``bool``
``suc``         the successor constructor   ``n + 1``
``codes``       the numbers of the letters  ``[ord(c) for c in s]``
                of a string
``impossible``  a case with no instances    raises if ever reached
``rewrite``     replaces the left side of   its second argument
                an equation in the goal
``linear``      a proof found by linear     the proof ``Refl()``
                arithmetic from its facts
``follows``     an equation that follows    the proof ``Refl()``
                from the given ones
``decreases``   first in ``while``: a       nothing
                number that shrinks in
                every round, and facts
``given``       what an ``if`` around it    the proof ``Refl()``
                or a ``while`` above it
                says about its condition
==============  ==========================  =================================

``...`` may stand for a value that is still to be written.  The checker then
refuses the declaration and says what each such place needs.
"""

from __future__ import annotations

from typing import TypeVar


class _TypeForm:
    """A name that only ever appears inside types."""

    __slots__ = ("_name",)

    def __init__(self, name):
        self._name = name

    def __getitem__(self, item):
        return self

    def __repr__(self):
        return self._name


Type = _TypeForm("Type")
Type1 = _TypeForm("Type1")
Level = _TypeForm("Level")
Pi = _TypeForm("Pi")
Fn = _TypeForm("Fn")
Implicit = _TypeForm("Implicit")


class Data:
    """Base class of every inductive family.

    Subscripting a family, as in ``Step[t, u]``, is how the source writes a
    type.  At run time it gives back the class, so a constructor may name its
    indexed family as a base.
    """

    __slots__ = ()

    def __class_getitem__(cls, item):
        return cls


Nat = int
Int = int
Bool = bool


def suc(n):
    if type(n) is int:
        return n + 1
    # Family bases are evaluated even under postponed annotations. Their
    # PEP 695 parameters are symbolic, and Data erases the applied index.
    # Keep arithmetic on ordinary values exactly as before.
    if isinstance(n, (TypeVar, _TypeForm)):
        return _TypeForm("suc")
    return n + 1


def codes(s):
    """The numbers of the letters of a string."""
    return [ord(letter) for letter in s]


def text(codes):
    """The string with letters of these numbers."""
    return "".join(map(chr, codes))


class _Part(type):
    """A constructor of ``Int``: calling it gives a plain ``int``.

    A class pattern asks ``isinstance``, and one that inherits from ``int``
    binds its only argument to the number itself.
    """

    def __instancecheck__(cls, value):
        return type(value) is int and cls.holds(value)

    def __call__(cls, n):
        return cls.build(n)


class nonneg(int, metaclass=_Part):
    @staticmethod
    def holds(value):
        return value >= 0

    @staticmethod
    def build(n):
        return n


class negsuc(int, metaclass=_Part):
    @staticmethod
    def holds(value):
        return value < 0

    @staticmethod
    def build(n):
        return -n - 1


def impossible(witness):
    raise AssertionError("a case the checker proved impossible was reached")


def rewrite(equation, value):
    return value


def linear(*facts):
    from pcc.proof.prelude import Refl

    return Refl()


def follows(*facts):
    from pcc.proof.prelude import Refl

    return Refl()


def decreases(size, *facts):
    return None


def given():
    from pcc.proof.prelude import Refl

    return Refl()
