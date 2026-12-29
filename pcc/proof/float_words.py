"""What the x86-64 backend asks the flags after a floating comparison, and what it does with bits.

``as_asked``: for each predicate of LLVM and each of the four outcomes, the
condition that ``self_backend_x86_mir_vector`` reads from the flags of
``ucomisd``, with the sides exchanged where it does that, is the answer of the
predicate. The flags are those of Intel's manual: ZF, PF and CF are 1, 1, 1
when a side is no number, 0, 0, 0 when the first is greater, 0, 0, 1 when it is
less and 1, 0, 0 when they are the same.

``magnitude``: shifting a number up and down by one bit clears its highest
bit and no other; ``sign``: shifting it down and up by all its bits but one
keeps that bit and clears every other. So ``fabs`` and ``copysign`` give the
bits of the answer, also for a zero, an infinity and what is no number.

``all_words``: a record that is copied word by word is the record, and
``one_word``: one more store then changes the word it is for and no other.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, Refl, absurd, cong, monus
from pcc.proof.runtime import Bool, Data, Nat, linear, rewrite


class Outcome(Data):
    """How two floating numbers compare."""


@dataclass(frozen=True)
class Less(Outcome):
    pass


@dataclass(frozen=True)
class Same(Outcome):
    pass


@dataclass(frozen=True)
class More(Outcome):
    pass


@dataclass(frozen=True)
class Neither(Outcome):
    """One of them is no number."""


class Predicate(Data):
    pass


@dataclass(frozen=True)
class Oeq(Predicate):
    pass


@dataclass(frozen=True)
class One(Predicate):
    pass


@dataclass(frozen=True)
class Olt(Predicate):
    pass


@dataclass(frozen=True)
class Ole(Predicate):
    pass


@dataclass(frozen=True)
class Ogt(Predicate):
    pass


@dataclass(frozen=True)
class Oge(Predicate):
    pass


@dataclass(frozen=True)
class Ord(Predicate):
    pass


@dataclass(frozen=True)
class Uno(Predicate):
    pass


@dataclass(frozen=True)
class Ueq(Predicate):
    pass


@dataclass(frozen=True)
class Une(Predicate):
    pass


@dataclass(frozen=True)
class Ult(Predicate):
    pass


@dataclass(frozen=True)
class Ule(Predicate):
    pass


@dataclass(frozen=True)
class Ugt(Predicate):
    pass


@dataclass(frozen=True)
class Uge(Predicate):
    pass


class Condition(Data):
    """What an instruction reads from the flags."""


@dataclass(frozen=True)
class A(Condition):
    """neither CF nor ZF"""


@dataclass(frozen=True)
class Ae(Condition):
    """not CF"""


@dataclass(frozen=True)
class B(Condition):
    """CF"""


@dataclass(frozen=True)
class Be(Condition):
    """CF or ZF"""


@dataclass(frozen=True)
class E(Condition):
    """ZF"""


@dataclass(frozen=True)
class Ne(Condition):
    """not ZF"""


@dataclass(frozen=True)
class P(Condition):
    """PF"""


@dataclass(frozen=True)
class Np(Condition):
    """not PF"""


def zero(how: Outcome) -> Bool:
    match how:
        case Same():
            return True
        case Neither():
            return True
        case _:
            return False


def parity(how: Outcome) -> Bool:
    match how:
        case Neither():
            return True
        case _:
            return False


def carry(how: Outcome) -> Bool:
    match how:
        case Less():
            return True
        case Neither():
            return True
        case _:
            return False


def reads(asked: Condition, how: Outcome) -> Bool:
    match asked:
        case A():
            return False if carry(how) else (False if zero(how) else True)
        case Ae():
            return False if carry(how) else True
        case B():
            return carry(how)
        case Be():
            return True if carry(how) else zero(how)
        case E():
            return zero(how)
        case Ne():
            return False if zero(how) else True
        case P():
            return parity(how)
        case Np():
            return False if parity(how) else True


def exchanged(how: Outcome) -> Outcome:
    """How the second compares with the first."""
    match how:
        case Less():
            return More()
        case More():
            return Less()
        case _:
            return how


def answer(predicate: Predicate, how: Outcome) -> Bool:
    """What the backend's instructions give."""
    match predicate:
        case Oeq():
            return reads(Np(), how) if reads(E(), how) else False
        case One():
            return reads(Ne(), how)
        case Olt():
            return reads(A(), exchanged(how))
        case Ole():
            return reads(Ae(), exchanged(how))
        case Ogt():
            return reads(A(), how)
        case Oge():
            return reads(Ae(), how)
        case Ord():
            return reads(Np(), how)
        case Uno():
            return reads(P(), how)
        case Ueq():
            return reads(E(), how)
        case Une():
            return True if reads(Ne(), how) else reads(P(), how)
        case Ult():
            return reads(B(), how)
        case Ule():
            return reads(Be(), how)
        case Ugt():
            return reads(B(), exchanged(how))
        case Uge():
            return reads(Be(), exchanged(how))


def holds(predicate: Predicate, how: Outcome) -> Bool:
    """What LLVM's language reference says of each predicate."""
    match predicate:
        case Oeq():
            match how:
                case Same():
                    return True
                case _:
                    return False
        case One():
            match how:
                case Less():
                    return True
                case More():
                    return True
                case _:
                    return False
        case Olt():
            match how:
                case Less():
                    return True
                case _:
                    return False
        case Ole():
            match how:
                case Less():
                    return True
                case Same():
                    return True
                case _:
                    return False
        case Ogt():
            match how:
                case More():
                    return True
                case _:
                    return False
        case Oge():
            match how:
                case Same():
                    return True
                case More():
                    return True
                case _:
                    return False
        case Ord():
            match how:
                case Neither():
                    return False
                case _:
                    return True
        case Uno():
            match how:
                case Neither():
                    return True
                case _:
                    return False
        case Ueq():
            match how:
                case Same():
                    return True
                case Neither():
                    return True
                case _:
                    return False
        case Une():
            match how:
                case Same():
                    return False
                case _:
                    return True
        case Ult():
            match how:
                case Less():
                    return True
                case Neither():
                    return True
                case _:
                    return False
        case Ule():
            match how:
                case More():
                    return False
                case _:
                    return True
        case Ugt():
            match how:
                case More():
                    return True
                case Neither():
                    return True
                case _:
                    return False
        case Uge():
            match how:
                case Less():
                    return False
                case _:
                    return True


def as_asked(predicate: Predicate, how: Outcome) -> Eq[answer(predicate, how), holds(predicate, how)]:
    match predicate, how:
        case (Oeq(), Less()):
            return Refl()
        case (Oeq(), Same()):
            return Refl()
        case (Oeq(), More()):
            return Refl()
        case (Oeq(), Neither()):
            return Refl()
        case (One(), Less()):
            return Refl()
        case (One(), Same()):
            return Refl()
        case (One(), More()):
            return Refl()
        case (One(), Neither()):
            return Refl()
        case (Olt(), Less()):
            return Refl()
        case (Olt(), Same()):
            return Refl()
        case (Olt(), More()):
            return Refl()
        case (Olt(), Neither()):
            return Refl()
        case (Ole(), Less()):
            return Refl()
        case (Ole(), Same()):
            return Refl()
        case (Ole(), More()):
            return Refl()
        case (Ole(), Neither()):
            return Refl()
        case (Ogt(), Less()):
            return Refl()
        case (Ogt(), Same()):
            return Refl()
        case (Ogt(), More()):
            return Refl()
        case (Ogt(), Neither()):
            return Refl()
        case (Oge(), Less()):
            return Refl()
        case (Oge(), Same()):
            return Refl()
        case (Oge(), More()):
            return Refl()
        case (Oge(), Neither()):
            return Refl()
        case (Ord(), Less()):
            return Refl()
        case (Ord(), Same()):
            return Refl()
        case (Ord(), More()):
            return Refl()
        case (Ord(), Neither()):
            return Refl()
        case (Uno(), Less()):
            return Refl()
        case (Uno(), Same()):
            return Refl()
        case (Uno(), More()):
            return Refl()
        case (Uno(), Neither()):
            return Refl()
        case (Ueq(), Less()):
            return Refl()
        case (Ueq(), Same()):
            return Refl()
        case (Ueq(), More()):
            return Refl()
        case (Ueq(), Neither()):
            return Refl()
        case (Une(), Less()):
            return Refl()
        case (Une(), Same()):
            return Refl()
        case (Une(), More()):
            return Refl()
        case (Une(), Neither()):
            return Refl()
        case (Ult(), Less()):
            return Refl()
        case (Ult(), Same()):
            return Refl()
        case (Ult(), More()):
            return Refl()
        case (Ult(), Neither()):
            return Refl()
        case (Ule(), Less()):
            return Refl()
        case (Ule(), Same()):
            return Refl()
        case (Ule(), More()):
            return Refl()
        case (Ule(), Neither()):
            return Refl()
        case (Ugt(), Less()):
            return Refl()
        case (Ugt(), Same()):
            return Refl()
        case (Ugt(), More()):
            return Refl()
        case (Ugt(), Neither()):
            return Refl()
        case (Uge(), Less()):
            return Refl()
        case (Uge(), Same()):
            return Refl()
        case (Uge(), More()):
            return Refl()
        case (Uge(), Neither()):
            return Refl()


def at(bits: list[Bool], place: Nat) -> Bool:
    """The bit at ``place``, counted from the lowest."""
    match bits:
        case []:
            return False
        case [bit, *others]:
            match place:
                case 0:
                    return bit
                case _:
                    return at(others, place - 1)


def up(bits: list[Bool], top: Nat, count: Nat, place: Nat) -> Bool:
    """The bit at ``place`` of a word whose highest is ``top`` and that is shifted up."""
    return at(bits, monus(place, count)) if count <= place <= top else False


def down(bits: list[Bool], top: Nat, count: Nat, place: Nat) -> Bool:
    """The same for a shift down."""
    return at(bits, place + count) if place + count <= top else False


def up_and_down(bits: list[Bool], top: Nat, place: Nat) -> Bool:
    """Shifted up by one bit, and what this gives down by one."""
    return up(bits, top, 1, place + 1) if place + 1 <= top else False


def down_and_up(bits: list[Bool], top: Nat, place: Nat) -> Bool:
    """Shifted down by all its bits but one, and what this gives up by as many."""
    return (down(bits, top, top, monus(place, top)) if place <= top else False) if top <= place else False


def magnitude(bits: list[Bool], top: Nat, place: Nat) -> Eq[up_and_down(bits, top, place), at(bits, place) if place + 1 <= top else False]:
    match known(place + 1 <= top):
        case Inl(yes):
            return rewrite(yes, Refl())
        case Inr(no):
            return rewrite(no, Refl())


def nothing_left(place: Nat) -> Eq[monus(place, place), 0]:
    match place:
        case 0:
            return Refl()
        case _:
            return nothing_left(place - 1)


def sign(bits: list[Bool], top: Nat, place: Nat, inside: Eq[place <= top, True]) -> Eq[down_and_up(bits, top, place), at(bits, place) if top <= place else False]:
    match known(top <= place):
        case Inl(yes):
            same: Eq[place, top] = linear(yes, inside)
            reached: Eq[top <= top, True] = linear()
            all_down: Eq[0 + top, top] = linear()
            return rewrite(same, rewrite(nothing_left(top), rewrite(all_down, rewrite(reached, Refl()))))
        case Inr(no):
            return rewrite(no, Refl())


def copied(source: list[Nat], dest: list[Nat]) -> list[Nat]:
    """``dest`` after its words are written one after the other."""
    match source, dest:
        case [word, *words], [_, *others]:
            return [word, *copied(words, others)]
        case _, _:
            return dest


def same_size(source: list[Nat], dest: list[Nat]) -> Bool:
    match source, dest:
        case [], []:
            return True
        case [_, *words], [_, *others]:
            return same_size(words, others)
        case _, _:
            return False


def all_words(source: list[Nat], dest: list[Nat], alike: Eq[same_size(source, dest), True]) -> Eq[copied(source, dest), source]:
    match source, dest:
        case [], []:
            return Refl()
        case [_, *words], [_, *others]:
            return rewrite(all_words(words, others, alike), Refl())
        case [], [_, *_]:
            return absurd(linear(alike))
        case [_, *_], []:
            return absurd(linear(alike))


def written(words: list[Nat], place: Nat, value: Nat) -> list[Nat]:
    match words:
        case []:
            return []
        case [word, *others]:
            match place:
                case 0:
                    return [value, *others]
                case _:
                    return [word, *written(others, place - 1, value)]


def word_at(words: list[Nat], place: Nat) -> Nat:
    match words:
        case []:
            return 0
        case [word, *others]:
            match place:
                case 0:
                    return word
                case _:
                    return word_at(others, place - 1)


def count(words: list[Nat]) -> Nat:
    match words:
        case []:
            return 0
        case [_, *others]:
            return count(others) + 1


def one_word(words: list[Nat], place: Nat, value: Nat, other: Nat, inside: Eq[place < count(words), True]) -> Eq[
        word_at(written(words, place, value), other), value if place == other else word_at(words, other)]:
    match words:
        case []:
            return absurd(linear(inside))
        case [_, *others]:
            match place, other:
                case 0, 0:
                    return Refl()
                case 0, _:
                    return Refl()
                case _, 0:
                    return Refl()
                case _, _:
                    return one_word(others, place - 1, value, other - 1, linear(inside))
