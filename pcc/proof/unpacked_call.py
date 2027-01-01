"""A call with ``*`` and ``**`` operands gives the callable what Python gives it, without the tuple and the dict.

Python makes a tuple of the positional values and a dict of the keywords. The
runtime points at a slot for each value instead. A plain operand has one, and
so has an item of a tuple. A list and a dict can change while the call runs, so
their values and names are copied to words of a frame, ``held``.
``every_value_in_order``: whoever reads the slots finds the positional values
and then those of the keywords, each in Python's order.

``every_owner_goes_back``: the words of ``held`` that get an owner are those
that give one back, each once. ``held_has_room``: a call with no more values
than the entry takes never needs more words than the frame has.

The compiler leaves ``*x`` in its slot when evaluating the operands after it
runs nothing, and then the runtime unpacks it. Otherwise it is made a tuple
where it stands. ``same_as_python``: either way each operand gives the values
that it has at the point where Python unpacks it, and all side effects come in
Python's order. ``world`` is everything that code can change or see, with what
was unpacked until then. The only positional operand is unpacked after the
keywords, so it is the last part there, and ``**m`` is a part like ``*x``.

That a constant and a bound local run nothing when they are evaluated, that the
items of a constant run nothing either, and that the caller keeps its slots
until the call has returned are premises. What the entry does with the slots is
in ``keyword_words.py`` and ``kept_method.py``.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append, append_assoc, append_nil, length, length_append, mapped, mapped_append, reversed_onto
from pcc.proof.prelude import And, Both, Data, Eq, Inl, Inr, Or, Refl, cong, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, Pi, impossible, linear, rewrite
from pcc.proof.unpacked_call_source import (
    Changing, Entry, Fixed, Here, Item, Keyword, Mapping, Named, Operand, Place, Single, There, copies, counted, entry_held,
    entry_places, keyword, keyword_held, made_in_place, positional, positional_held, released, values_at_most, words_held,
)


# -- what a reader finds ---------------------------------------------------------

def word(held: list[Nat], index: Nat) -> Nat:
    match held:
        case []:
            return 0
        case [first, *rest]:
            return first if index == 0 else word(rest, index - 1)


def read(held: list[Nat], place: Place) -> Nat:
    match place:
        case There(value):
            return value
        case Here(index):
            return word(held, index)


def reads(held: list[Nat], places: list[Place]) -> list[Nat]:
    return mapped(places, lambda place: read(held, place))


def given(operands: list[Operand]) -> list[Nat]:
    """The items of Python's tuple."""
    match operands:
        case []:
            return []
        case [Single(value), *rest]:
            return [value, *given(rest)]
        case [Fixed(values), *rest]:
            return append(values, given(rest))
        case [Changing(values), *rest]:
            return append(values, given(rest))


def entry_values(entries: list[Entry]) -> list[Nat]:
    match entries:
        case []:
            return []
        case [Item(_, value), *rest]:
            return [value, *entry_values(rest)]


def named(operands: list[Keyword]) -> list[Nat]:
    """The values of Python's dict."""
    match operands:
        case []:
            return []
        case [Named(_, value), *rest]:
            return [value, *named(rest)]
        case [Mapping(entries), *rest]:
            return append(entry_values(entries), named(rest))


def word_after(before: list[Nat], value: Nat, after: list[Nat]) -> Eq[word(append(before, [value, *after]), length(before)), value]:
    match before:
        case []:
            return Refl()
        case [_, *rest]:
            return word_after(rest, value, after)


def one_more(before: list[Nat], value: Nat) -> Eq[length(append(before, [value])), length(before) + 1]:
    return length_append(before, [value])


def moved_on(before: list[Nat], value: Nat, after: list[Nat]) -> Eq[append(append(before, [value]), after), append(before, [value, *after])]:
    return append_assoc(before, [value], after)


def copies_read(before: list[Nat], values: list[Nat], after: list[Nat]) -> Eq[
    reads(append(before, append(values, after)), copies(length(before), values)), values
]:
    """The words behind a copied run find its values."""
    match values:
        case []:
            return Refl()
        case [value, *rest]:
            tail = append(rest, after)
            return rewrite(word_after(before, value, tail), cong(lambda found: [value, *found], trans(
                trans(
                    cong(lambda all: reads(all, copies(length(before) + 1, rest)), sym(moved_on(before, value, tail))),
                    cong(lambda first: reads(append(append(before, [value]), tail), copies(first, rest)), sym(one_more(before, value))),
                ),
                copies_read(append(before, [value]), rest, after),
            )))


def there_read(held: list[Nat], values: list[Nat]) -> Eq[reads(held, mapped(values, There)), values]:
    match values:
        case []:
            return Refl()
        case [value, *rest]:
            return cong(lambda found: [value, *found], there_read(held, rest))


def two_reads(held: list[Nat], first: list[Place], rest: list[Place], values: list[Nat], more: list[Nat],
              found: Eq[reads(held, first), values], then: Eq[reads(held, rest), more]) -> Eq[
    reads(held, append(first, rest)), append(values, more)
]:
    return trans(
        mapped_append(first, rest, lambda place: read(held, place)),
        trans(cong(lambda front: append(front, reads(held, rest)), found), cong(lambda back: append(values, back), then)),
    )


def behind(before: list[Nat], values: list[Nat], after: list[Nat], places: Fn[Nat, list[Place]], wanted: list[Nat],
           found: Eq[reads(append(append(before, values), after), places(length(append(before, values)))), wanted]) -> Eq[
    reads(append(before, append(values, after)), places(length(before) + length(values))), wanted
]:
    """The same words, with those of one operand more before them."""
    return trans(
        trans(
            cong(lambda all: reads(all, places(length(before) + length(values))), sym(append_assoc(before, values, after))),
            cong(lambda owners: reads(append(append(before, values), after), places(owners)), sym(length_append(before, values))),
        ),
        found,
    )


def positional_read(before: list[Nat], operands: list[Operand], after: list[Nat]) -> Eq[
    reads(append(before, append(positional_held(operands), after)), positional(operands, length(before))), given(operands)
]:
    match operands:
        case []:
            return Refl()
        case [Single(value), *rest]:
            return cong(lambda found: [value, *found], positional_read(before, rest, after))
        case [Fixed(values), *rest]:
            held = append(before, append(positional_held(rest), after))
            return two_reads(
                held, mapped(values, There), positional(rest, length(before)), values, given(rest),
                there_read(held, values), positional_read(before, rest, after),
            )
        case [Changing(values), *rest]:
            tail = append(positional_held(rest), after)
            return rewrite(append_assoc(values, positional_held(rest), after), two_reads(
                append(before, append(values, tail)), copies(length(before), values), positional(rest, length(before) + length(values)),
                values, given(rest), copies_read(before, values, tail),
                behind(before, values, tail, lambda owners: positional(rest, owners), given(rest),
                       positional_read(append(before, values), rest, after)),
            ))


def entries_read(before: list[Nat], entries: list[Entry], after: list[Nat]) -> Eq[
    reads(append(before, append(entry_held(entries), after)), entry_places(entries, length(before))), entry_values(entries)
]:
    match entries:
        case []:
            return Refl()
        case [Item(name, value), *rest]:
            tail = append(entry_held(rest), after)
            here: Eq[length(before) + 0, length(before)] = linear()
            return rewrite(here, rewrite(word_after(before, value, [name, *tail]), cong(
                lambda found: [value, *found],
                behind(before, [value, name], tail, lambda owners: entry_places(rest, owners), entry_values(rest),
                       entries_read(append(before, [value, name]), rest, after)),
            )))


def keyword_read(before: list[Nat], operands: list[Keyword], after: list[Nat]) -> Eq[
    reads(append(before, append(keyword_held(operands), after)), keyword(operands, length(before))), named(operands)
]:
    match operands:
        case []:
            return Refl()
        case [Named(_, value), *rest]:
            return cong(lambda found: [value, *found], keyword_read(before, rest, after))
        case [Mapping(entries), *rest]:
            own = entry_held(entries)
            tail = append(keyword_held(rest), after)
            return rewrite(append_assoc(own, keyword_held(rest), after), two_reads(
                append(before, append(own, tail)), entry_places(entries, length(before)), keyword(rest, length(before) + length(own)),
                entry_values(entries), named(rest), entries_read(before, entries, tail),
                behind(before, own, tail, lambda owners: keyword(rest, owners), named(rest),
                       keyword_read(append(before, own), rest, after)),
            ))


def held_by(operands: list[Operand], keywords: list[Keyword]) -> list[Nat]:
    """The words of the frame for a call."""
    return append(positional_held(operands), keyword_held(keywords))


def places_of(operands: list[Operand], keywords: list[Keyword]) -> list[Place]:
    """The slots that go to the entry."""
    return append(positional(operands, 0), keyword(keywords, length(positional_held(operands))))


def every_value_in_order(operands: list[Operand], keywords: list[Keyword]) -> Eq[
    reads(held_by(operands, keywords), places_of(operands, keywords)), append(given(operands), named(keywords))
]:
    first = positional_held(operands)
    last = keyword_held(keywords)
    all = append(first, last)
    return two_reads(
        all, positional(operands, 0), keyword(keywords, length(first)), given(operands), named(keywords),
        positional_read([], operands, last),
        trans(
            cong(lambda back: reads(append(first, back), keyword(keywords, length(first))), sym(append_nil(last))),
            keyword_read(first, keywords, []),
        ),
    )


# -- the owners in the frame --------------------------------------------------------

def last_counted(index: Nat, words: Nat) -> Eq[append(counted(index, words), [index + words]), counted(index, words + 1)]:
    match words:
        case 0:
            only: Eq[index + 0, index] = linear()
            return rewrite(only, Refl())
        case _:
            last: Eq[index + words, (index + 1) + (words - 1)] = linear()
            return rewrite(last, cong(lambda tail: [index, *tail], last_counted(index + 1, words - 1)))


def backwards(count: Nat, after: list[Nat]) -> Eq[reversed_onto(released(count), after), append(counted(0, count), after)]:
    match count:
        case 0:
            return Refl()
        case _:
            last: Eq[0 + (count - 1), count - 1] = linear()
            ends: Eq[append(counted(0, count - 1), [count - 1]), counted(0, count)] = trans(
                cong(lambda end: append(counted(0, count - 1), [end]), sym(last)), last_counted(0, count - 1),
            )
            return trans(
                backwards(count - 1, [count - 1, *after]),
                trans(
                    sym(append_assoc(counted(0, count - 1), [count - 1], after)),
                    cong(lambda words: append(words, after), ends),
                ),
            )


def every_owner_goes_back(count: Nat) -> Eq[reversed_onto(released(count), []), counted(0, count)]:
    """The last word first, and each that got an owner once."""
    nothing: list[Nat] = []
    return trans(backwards(count, nothing), append_nil(counted(0, count)))


def entries_need(entries: list[Entry]) -> Eq[length(entry_held(entries)), length(entry_values(entries)) * 2]:
    match entries:
        case []:
            return Refl()
        case [Item(_, _), *rest]:
            return linear(entries_need(rest))


def positional_need(operands: list[Operand]) -> Eq[length(positional_held(operands)) <= length(given(operands)) * 2, True]:
    match operands:
        case []:
            return Refl()
        case [Single(_), *rest]:
            return linear(positional_need(rest))
        case [Fixed(values), *rest]:
            return linear(positional_need(rest), length_append(values, given(rest)))
        case [Changing(values), *rest]:
            return linear(positional_need(rest), length_append(values, given(rest)), length_append(values, positional_held(rest)))


def keyword_need(operands: list[Keyword]) -> Eq[length(keyword_held(operands)) <= length(named(operands)) * 2, True]:
    match operands:
        case []:
            return Refl()
        case [Named(_, _), *rest]:
            return linear(keyword_need(rest))
        case [Mapping(entries), *rest]:
            return linear(keyword_need(rest), entries_need(entries), length_append(entry_values(entries), named(rest)),
                          length_append(entry_held(entries), keyword_held(rest)))


def held_has_room(operands: list[Operand], keywords: list[Keyword],
                  few: Eq[length(append(given(operands), named(keywords))) <= values_at_most(), True]) -> Eq[
    length(held_by(operands, keywords)) <= words_held(), True
]:
    return linear(few, positional_need(operands), keyword_need(keywords), length_append(given(operands), named(keywords)),
                  length_append(positional_held(operands), keyword_held(keywords)))


# -- when an operand is unpacked ------------------------------------------------------

class Part(Data):
    """An operand: what its evaluation and its unpacking do to the world."""


@dataclass(frozen=True)
class Evaluates(Part):
    evaluate: Fn[Nat, Nat]
    unpack: Fn[Nat, Nat]
    at_once: Bool


def python(parts: list[Part], world: Nat) -> Nat:
    match parts:
        case []:
            return world
        case [Evaluates(evaluate, unpack, _), *rest]:
            return python(rest, unpack(evaluate(world)))


def compiled(parts: list[Part], world: Nat) -> Nat:
    """The code of the compiler, which evaluates and makes what has to be made at once."""
    match parts:
        case []:
            return world
        case [Evaluates(evaluate, unpack, at_once), *rest]:
            return compiled(rest, unpack(evaluate(world)) if at_once else evaluate(world))


def unpacked(parts: list[Part], world: Nat) -> Nat:
    """The entry of the runtime, which unpacks the others."""
    match parts:
        case []:
            return world
        case [Evaluates(_, unpack, at_once), *rest]:
            return unpacked(rest, world if at_once else unpack(world))


class Quiet[parts: list[Part]](Data):
    """Evaluating these runs nothing, and so nothing among them is made at once."""


@dataclass(frozen=True)
class NoMore(Quiet[[]]):
    pass


@dataclass(frozen=True)
class AlsoQuiet[evaluate: Fn[Nat, Nat], unpack: Fn[Nat, Nat], rest: list[Part]](Quiet[[Evaluates(evaluate, unpack, False), *rest]]):
    nothing: Pi[Nat, lambda world: Eq[evaluate(world), world]]
    others: Quiet[rest]


class Sound[parts: list[Part]](Data):
    """Each part is made at once, or unpacking it does nothing, or those after it are quiet."""


@dataclass(frozen=True)
class Ended(Sound[[]]):
    pass


@dataclass(frozen=True)
class AtOnce[evaluate: Fn[Nat, Nat], unpack: Fn[Nat, Nat], rest: list[Part]](Sound[[Evaluates(evaluate, unpack, True), *rest]]):
    others: Sound[rest]


@dataclass(frozen=True)
class Plain[evaluate: Fn[Nat, Nat], unpack: Fn[Nat, Nat], rest: list[Part]](Sound[[Evaluates(evaluate, unpack, False), *rest]]):
    nothing: Pi[Nat, lambda world: Eq[unpack(world), world]]
    others: Sound[rest]


@dataclass(frozen=True)
class Later[evaluate: Fn[Nat, Nat], unpack: Fn[Nat, Nat], rest: list[Part]](Sound[[Evaluates(evaluate, unpack, False), *rest]]):
    quiet: Quiet[rest]
    others: Sound[rest]


def quiet_stays(parts: list[Part], quiet: Quiet[parts], world: Nat) -> Eq[compiled(parts, world), world]:
    match quiet:
        case NoMore():
            return Refl()
        case AlsoQuiet(nothing, others):
            return trans(
                quiet_stays(parts[1:], others, parts[0].evaluate(world)),
                nothing(world),
            )


def same_as_python(parts: list[Part], sound: Sound[parts], world: Nat) -> Eq[unpacked(parts, compiled(parts, world)), python(parts, world)]:
    match sound:
        case Ended():
            return Refl()
        case AtOnce(others):
            return same_as_python(parts[1:], others, parts[0].unpack(parts[0].evaluate(world)))
        case Plain(nothing, others):
            first = parts[0]
            rest = parts[1:]
            before = first.evaluate(world)
            return trans(
                cong(lambda seen: unpacked(rest, seen), nothing(compiled(rest, before))),
                trans(same_as_python(rest, others, before), cong(lambda seen: python(rest, seen), sym(nothing(before)))),
            )
        case Later(quiet, others):
            first = parts[0]
            rest = parts[1:]
            after = first.unpack(first.evaluate(world))
            return trans(
                cong(lambda seen: unpacked(rest, first.unpack(seen)), quiet_stays(rest, quiet, first.evaluate(world))),
                trans(cong(lambda seen: unpacked(rest, seen), sym(quiet_stays(rest, quiet, after))), same_as_python(rest, others, after)),
            )


def left_in_its_slot(star: Bool, several: Bool, constant: Bool, quiet: Bool,
                     left: Eq[made_in_place(star, several, constant, quiet), False]) -> Or[
    Or[Eq[star, False], Eq[several, False]], Or[Eq[constant, True], Eq[quiet, True]]
]:
    """An operand that is not made at once has nothing to unpack, comes last,
    is a constant, or has only quiet ones after it: the cases of ``Sound``."""
    match star:
        case False:
            return Inl(Inl(Refl()))
        case True:
            match several:
                case False:
                    return Inl(Inr(Refl()))
                case True:
                    match constant:
                        case True:
                            return Inr(Inl(Refl()))
                        case False:
                            match quiet:
                                case True:
                                    return Inr(Inr(Refl()))
                                case False:
                                    return impossible(left)


def the_only_one_waits(star: Bool, constant: Bool, quiet: Bool) -> Eq[made_in_place(star, False, constant, quiet), False]:
    """Python merges the keywords before it unpacks the only positional operand."""
    match star:
        case True:
            return Refl()
        case False:
            return Refl()
