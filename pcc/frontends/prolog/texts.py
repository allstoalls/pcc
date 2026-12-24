"""Names of atoms, characters, output, and the tables of the functors of a program."""
from pcc.ir.functional import Field, If, Int, Make, Switch, Text, Var

from .code import (
    ATOM, BUFFER, CELL, CHAR, DESCRIPTOR, FILLED, LAST, NAMES, PREFIX, both, do, either, get, is_kind, let, negate, p,
    put,
    switch,
)

V, I = Var, Int
CAPACITY = 4096  # Of the output buffer, in bytes.
GRAPHIC = "#$&*+-./:<=>?@^~\\"
# What stands for a character in a quoted atom.
ESCAPES = {"'": "\\'", "\n": "\\n", "\r": "\\r", "\t": "\\t", "\v": "\\v", "\f": "\\f", "\b": "\\b", "\a": "\\a",
           "\\": "\\\\"}
CASED = range(128, 0x530)  # The letters whose case a table tells: Latin, Greek and Cyrillic.


def between(name, low, high):
    return both(p("less_equal", I(low), V(name)), p("less_equal", V(name), I(high)))


def one_of(name, characters):
    return Switch(V(name), tuple((("int", ord(item)), I(1)) for item in characters), I(0))


def add_characters(code):
    call = code.call
    byte = lambda offset: p("bit_and", p("text_byte", V("text"), p("add", V("i"), I(offset))), I(63))
    lead = p("text_byte", V("text"), V("i"))
    code.define("character_at", ("text", "i"), let("b", lead, If(p("less", V("b"), I(128)), V("b"), If(
        p("less", V("b"), I(224)), join_bits(V("b"), 31, byte(1)), If(
            p("less", V("b"), I(240)), join_bits(V("b"), 15, byte(1), byte(2)),
            join_bits(V("b"), 7, byte(1), byte(2), byte(3)))))))
    code.define("width", ("c",), If(p("less", V("c"), I(128)), I(1), If(p("less", V("c"), I(2048)), I(2), If(
        p("less", V("c"), I(65536)), I(3), I(4)))))
    put_byte = lambda offset, value: p("set_text_byte", V("text"), p("add", V("i"), I(offset)), value)
    six = lambda shift: p("bit_or", I(128), p("bit_and", p("shift_right", V("c"), I(shift)), I(63)))
    # Gives the index after the character.
    code.define("put_character", ("text", "i", "c"), let("n", call("width", V("c")), do(switch(V("n"), (
        (("int", 1), put_byte(0, V("c"))),
        (("int", 2), do(put_byte(0, p("bit_or", I(192), p("shift_right", V("c"), I(6)))), put_byte(1, six(0)))),
        (("int", 3), do(put_byte(0, p("bit_or", I(224), p("shift_right", V("c"), I(12)))), put_byte(1, six(6)),
                        put_byte(2, six(0))))),
        do(put_byte(0, p("bit_or", I(240), p("shift_right", V("c"), I(18)))), put_byte(1, six(12)),
           put_byte(2, six(6)), put_byte(3, six(0)))), p("add", V("i"), V("n")))))
    code.define("character_text", ("c",), let("text", p("new_text", call("width", V("c"))), do(
        call("put_character", V("text"), I(0), V("c")), V("text"))))
    code.define("letter", ("c",), either(between("c", 97, 122), either(between("c", 65, 90), either(
        between("c", 48, 57), either(p("equal", V("c"), I(95)), p("less", I(160), V("c")))))))
    code.define("graphic", ("c",), one_of("c", GRAPHIC))
    table = bytearray((len(CASED) + 7) // 8)
    for index, number in enumerate(CASED):
        if chr(number).isalpha() and not chr(number).isupper():
            table[index // 8] |= 1 << index % 8
    index = p("subtract", V("c"), I(CASED.start))
    code.define("small_letter", ("c",), If(p("less", V("c"), I(128)), between("c", 97, 122), If(
        p("less", V("c"), I(CASED.stop)), p("bit_and", I(1), p(
            "shift_right", p("text_byte", Text(bytes(table)), p("shift_right", index, I(3))),
            p("bit_and", index, I(7)))), negate(between("c", 0x2000, 0x2BFF)))))


def join_bits(lead, mask, *rest):
    value = p("bit_and", lead, I(mask))
    for item in rest:
        value = p("bit_or", p("shift_left", value, I(6)), item)
    return value


def add_output(code):
    call = code.call
    code.define("flush", (), let("n", get(FILLED), If(p("equal", V("n"), I(0)), I(0), let(
        "text", p("new_text", V("n")), do(
            p("copy_text", V("text"), I(0), get(BUFFER), I(0), V("n")), put(FILLED, I(0)),
            call("write_out", V("text")))))))
    code.define("write_out", ("text",), If(
        p("equal", get(DESCRIPTOR), I(2)), p("write_error", V("text")), p("write", V("text"))))
    code.define("put_text", ("text",), let("n", p("length", V("text")), If(
        p("equal", V("n"), I(0)), I(1), do(
            put(PREFIX, I(0)), put(LAST, call("character_at", V("text"), call("character_start", V("text"), p(
                "subtract", V("n"), I(1))))),
            If(p("less", I(CAPACITY), p("add", get(FILLED), V("n"))), call("flush"), I(0)),
            If(p("less", I(CAPACITY), V("n")), call("write_out", V("text")), do(
                p("copy_text", get(BUFFER), get(FILLED), V("text"), I(0), V("n")),
                put(FILLED, p("add", get(FILLED), V("n"))))),
            # A line is visible at once.
            If(p("equal", p("text_byte", V("text"), p("subtract", V("n"), I(1))), I(10)), call("flush"), I(0)),
            I(1)))))
    code.define("character_start", ("text", "i"), If(
        p("equal", p("bit_and", p("text_byte", V("text"), V("i")), I(192)), I(128)),
        call("character_start", V("text"), p("subtract", V("i"), I(1))), V("i")))
    # Two tokens need a space between them when they would read as one.
    code.define("touches", ("last", "next"), If(p("equal", V("last"), I(48)), either(
        one_of("next", "'("), call("letter", V("next"))), If(call("letter", V("last")), either(
            p("equal", V("next"), I(40)), call("letter", V("next"))), If(
                call("graphic", V("last")), call("graphic", V("next")),
                both(p("equal", V("last"), I(39)), p("equal", V("next"), I(39)))))))
    code.define("put_token", ("text",), If(p("equal", p("length", V("text")), I(0)), I(1), do(
        If(call("touches", get(LAST), call("character_at", V("text"), I(0))), call("put_text", Text(b" ")), I(0)),
        call("put_text", V("text")))))
    code.define("integer_text", ("n",), If(p("less", V("n"), I(0)), call(
        "digits", V("n"), I(1), Text(b"-")), call("digits", p("subtract", I(0), V("n")), I(0), Text(b""))))
    # The number is not positive, because the smallest one has no opposite.
    code.define("digits", ("n", "sign", "start"), let("size", call("digit_count", V("n"), I(1)), let(
        "text", p("new_text", p("add", V("size"), V("sign"))), do(
            p("copy_text", V("text"), I(0), V("start"), I(0), V("sign")),
            call("put_digits", V("text"), p("add", V("size"), V("sign")), V("n")), V("text")))))
    code.define("digit_count", ("n", "size"), If(p("less", I(-10), V("n")), V("size"), call(
        "digit_count", p("quotient", V("n"), I(10)), p("add", V("size"), I(1)))))
    code.define("put_digits", ("text", "end", "n"), let("at", p("subtract", V("end"), I(1)), do(
        p("set_text_byte", V("text"), V("at"), p("subtract", I(48), p("remainder", V("n"), I(10)))),
        If(p("less", I(-10), V("n")), I(0), call("put_digits", V("text"), V("at"), p("quotient", V("n"), I(10)))))))


def add_quotes(code):
    call = code.call
    code.define("bare", ("text",), let("n", p("length", V("text")), If(p("equal", V("n"), I(0)), I(0), let(
        "c", call("character_at", V("text"), I(0)), If(
            call("small_letter", V("c")), call("all_letters", V("text"), I(0), V("n")), If(
                call("graphic", V("c")), both(call("all_graphic", V("text"), I(0), V("n")), negate(either(
                    both(p("equal", V("c"), I(ord("."))), p("equal", V("n"), I(1))),
                    both(p("equal", V("c"), I(ord("/"))), both(p("less", I(1), V("n")), p(
                        "equal", p("text_byte", V("text"), I(1)), I(ord("*")))))))), either(
                            both(p("equal", V("n"), I(1)), one_of("c", "!;")), both(p("equal", V("n"), I(2)), let(
                                "d", p("text_byte", V("text"), I(1)), either(
                                    both(p("equal", V("c"), I(ord("["))), p("equal", V("d"), I(ord("]")))),
                                    both(p("equal", V("c"), I(ord("{"))), p("equal", V("d"), I(ord("}"))))))))))))))
    for name, test in (("all_letters", "letter"), ("all_graphic", "graphic")):
        code.define(name, ("text", "i", "n"), If(p("less", V("i"), V("n")), let(
            "c", call("character_at", V("text"), V("i")), both(call(test, V("c")), call(
                name, V("text"), p("add", V("i"), call("width", V("c"))), V("n")))), I(1)))
    code.define("quoted_text", ("text",), If(call("bare", V("text")), V("text"), let(
        "n", call("quoted_size", V("text"), I(0), I(2)), let("result", p("new_text", V("n")), do(
            p("set_text_byte", V("result"), I(0), I(39)), call("put_quoted", V("text"), I(0), V("result"), I(1)),
            p("set_text_byte", V("result"), p("subtract", V("n"), I(1)), I(39)), V("result"))))))
    following = p("add", V("i"), call("width", V("c")))
    code.define("quoted_size", ("text", "i", "size"), If(p("less", V("i"), p("length", V("text"))), let(
        "c", call("character_at", V("text"), V("i")), call(
            "quoted_size", V("text"), following, p("add", V("size"), p("length", call("escaped", V("c")))))),
        V("size")))
    code.define("put_quoted", ("text", "i", "result", "at"), If(p("less", V("i"), p("length", V("text"))), let(
        "c", call("character_at", V("text"), V("i")), let("part", call("escaped", V("c")), do(
            p("copy_text", V("result"), V("at"), V("part"), I(0), p("length", V("part"))),
            call("put_quoted", V("text"), following, V("result"), p("add", V("at"), p("length", V("part"))))))),
        I(0)))
    invisible = either(p("less", V("c"), I(32)), either(between("c", 127, 160), either(
        between("c", 0x2000, 0x200A), either(between("c", 0x2028, 0x2029), one_of("c", "\u1680\u202f\u205f\u3000")))))
    code.define("escaped", ("c",), switch(V("c"), [
        (("int", ord(item)), Text(text.encode("ascii"))) for item, text in ESCAPES.items()], If(
            invisible, call("hexadecimal", V("c")), call("character_text", V("c")))))
    code.define("hexadecimal", ("c",), let("n", call("hexadecimal_size", V("c"), I(1)), let(
        "text", p("new_text", p("add", V("n"), I(3))), do(
            p("copy_text", V("text"), I(0), Text(b"\\x"), I(0), I(2)),
            call("put_hexadecimal", V("text"), p("add", V("n"), I(1)), V("c")),
            p("set_text_byte", V("text"), p("add", V("n"), I(2)), I(92)), V("text")))))
    code.define("hexadecimal_size", ("c", "n"), If(p("less", V("c"), I(16)), V("n"), call(
        "hexadecimal_size", p("shift_right", V("c"), I(4)), p("add", V("n"), I(1)))))
    code.define("put_hexadecimal", ("text", "at", "c"), do(
        p("set_text_byte", V("text"), V("at"), p("text_byte", Text(b"0123456789abcdef"), p(
            "bit_and", V("c"), I(15)))), If(p("less", V("c"), I(16)), I(0), call(
                "put_hexadecimal", V("text"), p("subtract", V("at"), I(1)), p("shift_right", V("c"), I(4))))))


def add_lists(code):
    """Texts and the lists of their characters or codes."""
    call = code.call
    element = If(V("codes"), V("c"), p("special_%d" % CHAR, V("c")))
    code.define("text_list", ("text", "end", "codes", "tail"), If(p("equal", V("end"), I(0)), V("tail"), let(
        "i", call("character_start", V("text"), p("subtract", V("end"), I(1))), let(
            "c", call("character_at", V("text"), V("i")), call("text_list", V("text"), V("i"), V("codes"), code.make(
                ".", element, V("tail")))))))
    code.define("text_length", ("text", "i", "n"), If(p("less", V("i"), p("length", V("text"))), call(
        "text_length", V("text"), p("add", V("i"), call("width", call("character_at", V("text"), V("i")))),
        p("add", V("n"), I(1))), V("n")))
    # The bytes of a list of characters or codes that the library has checked.
    code.define("list_text", ("list",), let("text", p("new_text", call("list_size", V("list"), I(0))), do(
        call("put_list", V("list"), V("text"), I(0)), V("text"))))
    cell = code.tag(".", 2)
    code.define("character_of", ("list",), let("c", call("deref", Field(V("list"), 0)), If(
        p("is_integer", V("c")), V("c"), p("special_payload", V("c")))))
    code.define("list_size", ("list", "n"), let("list", call("deref", V("list")), Switch(V("list"), ((cell, call(
        "list_size", Field(V("list"), 1), p("add", V("n"), call("width", call("character_of", V("list")))))),),
        V("n"))))
    code.define("put_list", ("list", "text", "i"), let("list", call("deref", V("list")), Switch(V("list"), ((
        cell, let("next", call("put_character", V("text"), V("i"), call("character_of", V("list"))), call(
            "put_list", Field(V("list"), 1), V("text"), V("next")))),), I(0))))


def add_names(code):
    """The table of atoms that appear at run time. It is made when the first one is looked up."""
    call = code.call
    # NAMES is a cell: how many atoms there are, the texts of the new ones, and the buckets of all.
    code.define("new_atom_text", ("n",), p("field_at", Field(get(NAMES), 1), p("subtract", V("n"), call("known"))))
    code.define("intern", ("text",), let("n", p("length", V("text")), If(both(p("less", I(0), V("n")), p(
        "equal", call("width", call("character_at", V("text"), I(0))), V("n"))), p(
            "special_%d" % CHAR, call("character_at", V("text"), I(0))), do(
                If(is_missing(), call("make_names"), I(0)), call(
                    "find", V("text"), call("hash", V("text"), I(0), I(7)))))))
    code.define("hash", ("text", "i", "h"), If(p("less", V("i"), p("length", V("text"))), call(
        "hash", V("text"), p("add", V("i"), I(1)), p("bit_and", p("add", p("multiply", V("h"), I(31)), p(
            "text_byte", V("text"), V("i"))), I(0xFFFFFFF))), V("h")))
    bucket = p("remainder", V("hash"), p("length", V("buckets")))
    code.define("find", ("text", "hash"), let("names", get(NAMES), let("buckets", Field(V("names"), 2), let(
        "found", call("find_in", p("field_at", V("buckets"), bucket), V("text")), If(
            p("is_integer", V("found")), call("add_name", V("text"), V("hash")), V("found"))))))
    code.define("find_in", ("entry", "text"), If(p("is_integer", V("entry")), I(0), If(
        p("equal", call("order_texts", call("atom_text", Field(V("entry"), 0)), V("text"), I(0)), I(0)),
        Field(V("entry"), 0), call("find_in", Field(V("entry"), 1), V("text")))))
    code.define("add_name", ("text", "hash"), let("names", get(NAMES), let("n", Field(V("names"), 0), let(
        "texts", Field(V("names"), 1), let("slot", p("subtract", V("n"), call("known")), do(
            If(p("equal", V("slot"), p("length", V("texts"))), call("grow_names", V("names"), V("texts")), I(0)),
            p("assign_field", Field(V("names"), 1), V("slot"), V("text")),
            p("assign_field", V("names"), I(0), p("add", V("n"), I(1))),
            call("add_entry", Field(V("names"), 2), V("hash"), p("special_%d" % ATOM, V("n")))))))))
    code.define("add_entry", ("buckets", "hash", "atom"), do(p("assign_field", V("buckets"), bucket, Make(
        CELL, (V("atom"), p("field_at", V("buckets"), bucket)))), V("atom")))
    code.define("grow_names", ("names", "texts"), let("n", p("length", V("texts")), let(
        "more", p("new_array", p("multiply", V("n"), I(2)), I(0)), do(
            call("move_fields", V("texts"), V("more"), I(0), V("n")), p("assign_field", V("names"), I(1), V("more"))))))
    code.define("move_fields", ("from", "to", "i", "n"), If(p("less", V("i"), V("n")), do(
        p("assign_field", V("to"), V("i"), p("field_at", V("from"), V("i"))),
        call("move_fields", V("from"), V("to"), p("add", V("i"), I(1)), V("n"))), I(0)))
    code.define("make_names", (), do(put(NAMES, Make(CELL, (call("known"), p("new_array", I(64), I(0)), p(
        "new_array", I(1021), I(0))))), call("add_known", I(0), call("known"))))
    code.define("add_known", ("i", "n"), If(p("less", V("i"), V("n")), let(
        "atom", p("special_%d" % ATOM, V("i")), do(call("add_entry", Field(get(NAMES), 2), call(
            "hash", call("atom_text", V("atom")), I(0), I(7)), V("atom")), call(
                "add_known", p("add", V("i"), I(1)), V("n")))), I(0)))
    code.define("order_atoms", ("a", "b"), If(p("same_word", V("a"), V("b")), I(0), call(
        "order_texts", call("atom_text", V("a")), call("atom_text", V("b")), I(0))))
    # The order of UTF-8 bytes is that of the characters.
    code.define("order_texts", ("a", "b", "i"), If(p("less", V("i"), p("length", V("a"))), If(
        p("less", V("i"), p("length", V("b"))), let("x", p("text_byte", V("a"), V("i")), let(
            "y", p("text_byte", V("b"), V("i")), If(p("equal", V("x"), V("y")), call(
                "order_texts", V("a"), V("b"), p("add", V("i"), I(1))), call("order", V("x"), V("y"))))),
        I(1)), If(p("equal", V("i"), p("length", V("b"))), I(0), I(-1))))


def is_missing():
    return p("is_integer", get(NAMES))


def add_tables(code):
    """What depends on all atoms and functors of the program, so it is made last."""
    call = code.call
    functors = list(code.functors.items())
    code.define("name", ("t",), If(p("is_integer", V("t")), V("t"), switch(V("t"), [
        (("tag", tag), code.atom(name)) for (name, _), tag in functors], If(
            p("is_array", V("t")), p("field_at", V("t"), I(0)), V("t")))))
    code.define("arity", ("t",), If(either(p("is_integer", V("t")), p("not_equal", p("special_kind", V("t")), I(-1))),
                                    I(0), If(p("is_array", V("t")), p("subtract", p("length", V("t")), I(1)),
                                             If(p("is_float", V("t")), I(0), p("field_count", V("t"))))))
    empty = lambda tag, arity: Make(tag, (I(0),) * arity)
    code.define("blank", ("t",), switch(V("t"), [
        (("tag", tag), empty(tag, arity)) for (_, arity), tag in functors], p(
            "new_array", p("length", V("t")), p("field_at", V("t"), I(0)))))
    by_name = {}
    for (name, arity), tag in functors:
        by_name.setdefault(name, []).append((("int", arity), empty(tag, arity)))
    general = p("new_array", p("add", V("n"), I(1)), V("name"))
    code.define("compound", ("name", "n"), switch(V("name"), [
        (code.atom_key(name), switch(V("n"), cases, general)) for name, cases in by_name.items()], general))
    atoms = list(code.atoms.items())
    code.define("atom_text", ("a",), If(is_kind(V("a"), CHAR), call("character_text", p("special_payload", V("a"))),
                                        switch(V("a"), [
        (("special", ATOM, number), Text(name.encode("utf-8"))) for name, number in atoms],
        call("new_atom_text", p("special_payload", V("a"))))))
    code.define("known", (), I(len(atoms)))
