"""Programs written directly in the terms of the functional middle layer."""
import re
import struct

import pytest

from pcc.ir.functional import (
    Call, Capture, Delay, Field, Float, Force, Global, If, Int, Join, Jump, Lambda, Let, LetRec, Make, Primitive, Program,
    Raise, Special, Spread, Steps, Stop, Suspend, Switch, Text, Try, Var, compile_program,
)

from pcc.ir.functional.memory import c_address, c_function

from .execution import HOST, UNAVAILABLE, c_object, execute

pytestmark = pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
V, I, L = Var, Int, Lambda


def p(name, *arguments):
    return Primitive(name, arguments)


def show(term):
    return Let("_", p("write_integer", term), p("write", Text(b"\n")))


def run(tmp_path, *definitions, **options):
    """Two rounds: the second one sees memory that the first gave back."""
    return execute(compile_program(Program(definitions, **options), HOST), tmp_path, 2)


def check(tmp_path, expected, *definitions, **options):
    outcome = run(tmp_path, *definitions, **options)
    assert (outcome.status, outcome.output, outcome.errors, outcome.growth) == (0, expected * 2, "", (0, 0))


UPTO = ("upto", L(("n",), LetRec((("go", L(("i", "acc"), If(
    p("equal", V("i"), I(0)), V("acc"),
    Call(V("go"), (p("subtract", V("i"), I(1)), Make(1, (V("i"), V("acc"))))))),),),
    Call(V("go"), (V("n"), I(0))))))
SUM = ("sum", L(("l",), Switch(V("l"), (
    (("int", 0), I(0)), (("tag", 1), p("add", Field(V("l"), 0), Call(Global("sum"), (Field(V("l"), 1),))))))))
MAP = ("map", L(("f", "l"), Switch(V("l"), (
    (("int", 0), I(0)),
    (("tag", 1), Let("head", Call(V("f"), (Field(V("l"), 0),)),
                     Make(1, (V("head"), Call(Global("map"), (V("f"), Field(V("l"), 1)))))))))))


def test_a_loop_neither_allocates_nor_grows_the_stack(tmp_path):
    loop = LetRec((("loop", L(("i", "sum"), If(
        p("equal", V("i"), I(0)), V("sum"),
        Call(V("loop"), (p("subtract", V("i"), I(1)), p("add", V("sum"), V("i"))))))),),
        Call(V("loop"), (I(1000000), I(0))))
    module = compile_program(Program(((None, show(loop)),)), HOST)
    assert "pcc_rt_object_alloc" not in str(module)
    outcome = execute(module, tmp_path)
    assert outcome.output == "500000500000\n" and outcome.growth == (0, 0)


def test_mutually_recursive_functions_call_each_other_last(tmp_path):
    def parity(other, end):
        return L(("n",), If(p("equal", V("n"), I(0)), I(end), Call(Global(other), (p("subtract", V("n"), I(1)),))))
    check(tmp_path, "0\n", ("even", parity("odd", 1)), ("odd", parity("even", 0)),
          (None, show(Call(Global("even"), (I(3000001),)))))


def test_a_closure_captures_values_and_data_is_given_back(tmp_path):
    triple = L(("x",), p("multiply", V("x"), V("k")))
    check(tmp_path, "165\n500500\n", UPTO, SUM, MAP,
          (None, Let("k", I(3), show(Call(Global("sum"), (Call(Global("map"), (
              triple, Call(Global("upto"), (I(10),)))),))))),
          (None, show(Call(Global("sum"), (Call(Global("upto"), (I(1000),)),)))))


def test_a_top_level_value_is_evaluated_once(tmp_path):
    check(tmp_path, "7\n10\n10\n", UPTO, SUM, ("xs", Let("_", show(I(7)), Call(Global("upto"), (I(4),)))),
          *[(None, show(Call(Global("sum"), (Global("xs"),))))] * 2)


def test_partial_and_excess_application(tmp_path):
    digits = L(("a", "b", "c"), p("add", V("a"), p("add", p("multiply", V("b"), I(10)),
                                                     p("multiply", V("c"), I(100)))))
    nested = L(("a",), L(("b",), L(("c",), p("subtract", p("subtract", V("a"), V("b")), V("c")))))
    nine = L(tuple("abcdefghi"), p("add", V("a"), p("subtract", V("i"), V("e"))))
    f = Let("f", Call(Global("digits"), (I(1),)), Let("g", Call(V("f"), (I(2),)), Let(
        "_", show(Call(V("g"), (I(3),))), Let("_", show(Call(V("g"), (I(4),))), show(Call(V("f"), (I(5), I(6))))))))
    check(tmp_path, "321\n421\n651\n77\n57\n5\n", ("digits", digits), ("nested", nested), ("nine", nine), (None, f),
          (None, Let("k", Global("nested"), show(Call(V("k"), (I(100), I(20), I(3)))))),
          (None, show(Call(Global("nine"), tuple(I(n * n) for n in range(1, 10))))),
          (None, Let("k", Call(Global("nine"), (I(1), I(2))), show(Call(V("k"), tuple(map(I, range(3, 10))))))),
          curried=True)


def test_wrong_calls_stop_a_language_without_currying(tmp_path):
    one = ("one", L(("x",), V("x")))
    outcome = run(tmp_path, one, (None, Let("f", Global("one"), Call(V("f"), (I(1), I(2))))), arity_message=b"arity\n")
    assert (outcome.status, outcome.errors) == (2, "arity\n")
    outcome = run(tmp_path, (None, Let("f", I(3), Call(V("f"), (I(1),)))), call_message=b"call\n")
    assert (outcome.status, outcome.errors) == (2, "call\n")


def test_a_delayed_value_runs_once_and_only_on_demand(tmp_path):
    once = Let("d", Delay(Let("_", show(I(1)), I(5))), Let("e", Delay(show(I(9))), show(
        p("add", Force(V("d")), Force(V("d"))))))
    stream = ("from", L(("n",), Make(1, (V("n"), Delay(Call(Global("from"), (p("add", V("n"), I(1)),)))))))
    nth = ("nth", L(("s", "k"), If(p("equal", V("k"), I(0)), Field(V("s"), 0), Call(Global("nth"), (
        Force(Field(V("s"), 1)), p("subtract", V("k"), I(1)))))))
    check(tmp_path, "1\n10\n2005\n", stream, nth, (None, once),
          (None, show(Call(Global("nth"), (Call(Global("from"), (I(5),)), I(2000))))))


def test_a_delayed_value_can_contain_itself_but_not_need_itself(tmp_path):
    ones = LetRec((("ones", Delay(Make(1, (I(7), V("ones"))))),), Let("cell", Force(V("ones")), show(
        p("add", Field(V("cell"), 0), Field(Force(Field(V("cell"), 1)), 0)))))
    outcome = run(tmp_path, (None, ones))
    # The observer only counts references. The collector of the runtime frees this cycle.
    assert outcome.output == "14\n14\n" and outcome.growth == (0, 2)
    loop = LetRec((("x", Delay(p("add", Force(V("x")), I(1)))),), show(Force(V("x"))))
    outcome = run(tmp_path, (None, loop), loop_message=b"loop\n")
    assert (outcome.status, outcome.errors) == (2, "loop\n")


def test_branches_share_a_join_point(tmp_path):
    body = Join("end", ("v",), p("add", V("v"), p("length", V("t"))), If(
        p("less", V("z"), I(5)), Jump("end", (I(10),)), If(p("less", V("z"), I(9)), Jump("end", (V("z"),)), I(0))))
    choose = ("choose", L(("z",), Let("t", Text(b"ab"), body)))
    check(tmp_path, "12\n9\n0\n", choose, *[(None, show(Call(Global("choose"), (I(n),)))) for n in (3, 7, 12)])


def test_a_switch_tells_constants_and_tags_apart(tmp_path):
    kind = ("kind", L(("v",), Switch(V("v"), (
        (("special", 1, 0), I(1)), (("special", 1, 7), I(2)), (("int", -1), I(3)), (("tag", 4), I(4)),
        (("tag", 9), Field(V("v"), 0))), I(0))))
    values = (Special(1), Special(1, 7), I(-1), Make(4, ()), Make(9, (I(6),)), I(5), Special(2), Text(b""), Float(1.0))
    check(tmp_path, "1\n2\n3\n4\n6\n0\n0\n0\n0\n", kind, *[(None, show(Call(Global("kind"), (v,)))) for v in values])


def test_captured_values_beyond_the_registers_travel_in_one_object(tmp_path):
    names = "bcdefgh"
    total = V("m")
    for name in names:
        total = p("add", total, V(name))
    body = LetRec((("loop", L(("n", "m"), If(p("equal", V("n"), I(0)), V("m"), Call(V("loop"), (
        p("subtract", V("n"), I(1)), total))))),), Call(V("loop"), (I(3), I(0))))
    for name, previous in reversed(list(zip(names, "a" + names))):
        body = Let(name, p("add", V(previous), I(1)), body)
    check(tmp_path, "84\n", ("f", L(("a",), body)), (None, show(Call(Global("f"), (I(0),)))))


def test_integers_wrap_to_63_bits_and_report_overflow(tmp_path):
    big, small = (1 << 62) - 1, -1 << 62
    cases = [(p("add", I(big), I(1)), small), (p("subtract", I(small), I(1)), big), (p("multiply", I(big), I(2)), -2),
             (p("quotient", I(-7), I(2)), -3), (p("remainder", I(-7), I(2)), -1), (p("shift_left", I(3), I(61)), -1 << 61),
             (p("shift_right", I(-5), I(1)), -3), (p("shift_right_logical", I(-1), I(1)), big),
             (p("bit_xor", I(6), I(-1)), -7), (p("sum_overflows", I(big), I(1)), 1), (p("sum_overflows", I(big), I(0)), 0),
             (p("difference_overflows", I(small), I(1)), 1), (p("difference_overflows", I(0), I(small)), 1),
             (p("difference_overflows", I(-1), I(small)), 0), (p("product_overflows", I(1 << 31), I(1 << 31)), 1),
             (p("product_overflows", I(1 << 31), I(-(1 << 31))), 0), (p("product_overflows", I(small), I(-1)), 1),
             (p("product_overflows", I(small), I(0)), 0)]
    check(tmp_path, "".join(f"{value}\n" for _, value in cases), *[(None, show(term)) for term, _ in cases])


EDGES = (0, 1, -1, -10, 1 << 30, (1 << 62) - 1, 1 << 62, -(1 << 62) - 1, -(1 << 63))


def test_wide_integers_have_64_bits(tmp_path):
    signed = lambda value: (value + (1 << 63)) % (1 << 64) - (1 << 63)
    natural = lambda value: value % (1 << 64)
    wide = lambda value: p("wide_join", I(value >> 32), I(value & 0xFFFFFFFF))
    divided = lambda left, right: abs(left) // abs(right) * (1 if (left < 0) == (right < 0) else -1)
    operations = {
        "wide_add": lambda a, b: a + b, "wide_subtract": lambda a, b: a - b, "wide_multiply": lambda a, b: a * b,
        "wide_and": lambda a, b: a & b, "wide_or": lambda a, b: a | b, "wide_xor": lambda a, b: a ^ b,
        "wide_quotient": divided, "wide_remainder": lambda a, b: a - b * divided(a, b),
        "wide_quotient_unsigned": lambda a, b: natural(a) // natural(b),
        "wide_remainder_unsigned": lambda a, b: natural(a) % natural(b),
        "wide_equal": lambda a, b: a == b, "wide_not_equal": lambda a, b: a != b, "wide_less": lambda a, b: a < b,
        "wide_less_equal": lambda a, b: a <= b, "wide_below": lambda a, b: natural(a) < natural(b),
        "wide_below_equal": lambda a, b: natural(a) <= natural(b),
        "wide_high_product": lambda a, b: a * b >> 64,
        "wide_high_product_unsigned": lambda a, b: natural(a) * natural(b) >> 64,
    }
    shifts = {"wide_shift_left": lambda a, k: a << k, "wide_shift_right": lambda a, k: a >> k,
              "wide_shift_right_logical": lambda a, k: natural(a) >> k}
    counts = {"wide_ones": lambda a: natural(a).bit_count(), "wide_leading_zeros": lambda a: 64 - natural(a).bit_length(),
              "wide_trailing_zeros": lambda a: ((a & -a).bit_length() - 1) % 65}
    cases = [(name, (wide(a), wide(b)), signed(int(value(a, b)))) for name, value in operations.items() for a in EDGES
             for b in EDGES if b or "quotient" not in name and "remainder" not in name]
    cases += [(name, (wide(a), I(k)), signed(value(a, k))) for name, value in shifts.items() for a in EDGES
              for k in (0, 1, 31, 62, 63)]
    cases += [(name, (wide(a),), value(a)) for name, value in counts.items() for a in EDGES]
    # Each case computes twice, so the operands are used again after a box was read.
    wrong = [(None, If(p("wide_equal", Let("x", p(name, *arguments), p("wide_add", V("x"), I(0))), wide(expected)), I(0),
                       show(I(index)))) for index, (name, arguments, expected) in enumerate(cases)]
    outcome = execute(compile_program(Program(tuple(wrong)), HOST), tmp_path, 2)
    failed = [(cases[int(line)][0], cases[int(line)][2]) for line in outcome.output.split()]
    assert (outcome.status, failed, outcome.errors, outcome.growth) == (0, [], "", (0, 0))


def test_a_loop_over_wide_integers_allocates_only_for_large_ones(tmp_path):
    loop = LetRec((("loop", L(("i", "sum"), If(
        p("wide_equal", V("i"), I(0)), V("sum"),
        Call(V("loop"), (p("wide_subtract", V("i"), I(1)), p("wide_add", V("sum"), V("i"))))))),),
        Call(V("loop"), (I(1000000), I(0))))
    check(tmp_path, "500000500000\n", (None, show(loop)))


def test_texts_arrays_and_mutation(tmp_path):
    text = lambda: p("field_at", V("a"), I(1))
    body = Let("a", p("new_array", I(3), Text(b"x")), Let("_", p("assign_field", V("a"), I(1), p("new_text", I(3))), Let(
        "_", p("set_text_byte", text(), I(0), I(97)), Let("_", p("copy_text", text(), I(1), Text(b"QR"), I(0), I(2)), Let(
            "_", p("write", text()), show(p("add", p("length", V("a")), p("text_byte", text(), I(2)))))))))
    check(tmp_path, "aQR85\n", (None, body))


def test_what_is_only_read_is_not_counted(tmp_path):
    """A search through an array reads each element and its tag and changes no count."""
    search = ("search", L(("array", "wanted", "i"), If(
        p("equal", V("i"), p("length", V("array"))), I(-1),
        If(p("identical", p("field_at", V("array"), V("i")), V("wanted")), V("i"),
           If(p("is_text", p("field_at", V("array"), V("i"))), I(-2),
              Call(Global("search"), (V("array"), V("wanted"), p("add", V("i"), I(1)))))))))
    # Each element is released with the array, and the results are the same as with all counts.
    body = Let("x", Make(1, (I(7),)), Let("a", p("new_array", I(4), Make(1, (I(8),))), Let(
        "_", p("assign_field", V("a"), I(2), V("x")), Let(
            "_", show(Call(Global("search"), (V("a"), V("x"), I(0)))), Let(
                "_", show(Call(Global("search"), (V("a"), I(5), I(0)))), Let(
                    "_", p("assign_field", V("a"), I(1), Text(b"t")),
                    show(Call(Global("search"), (V("a"), V("x"), I(0))))))))))
    check(tmp_path, "2\n-1\n-2\n", search, (None, body))
    module = str(compile_program(Program((search, (None, body))), HOST))
    start = re.search(r"define internal i64 @__pcc_ml_f_search[^\n]*", module).start()
    code = module[start:module.index("\n}", start)]
    assert "@__pcc_ml_retain(" not in code
    # The array and the wanted value end on the three ways out. The index is an integer, which needs no end.
    assert code.count("@__pcc_ml_release(") == 6


def test_a_word_among_the_elements_of_an_array(tmp_path):
    def found(value, end=8, step=2):
        return show(p("find_word", V("a"), I(end), I(step), value))
    body = Let("x", Make(1, (I(7),)), Let("a", p("new_array", I(8), I(0)), in_order(
        p("assign_field", V("a"), I(6), V("x")), p("assign_field", V("a"), I(3), I(9)),
        found(V("x")), found(V("x"), 6), found(I(9)), found(I(9), 8, 1), found(I(0)), found(V("x"), 0),
        found(Make(1, (I(7),))))))
    check(tmp_path, "6\n-1\n-1\n3\n0\n-1\n-1\n", (None, body))


def in_order(*steps):
    """The value of the last term, after the others."""
    *first, last = steps
    for step in reversed(first):
        last = Let("_", step, last)
    return last


def every(*checks):
    """1 when every term is not zero."""
    result = I(1)
    for item in reversed(checks):
        result = If(item, result, I(0))
    return result


STORED = {  # name of the number: (its format, values and what is read back).
    "u8": ("B", {200: 200, 0x1FF: 0xFF, -1: 255}), "i8": ("b", {200: -56, 127: 127, -1: -1}),
    "u16": ("H", {0xFEDC: 0xFEDC, -2: 0xFFFE}), "i16": ("h", {0xFEDC: 0xFEDC - 0x10000, -2: -2}),
    "u32": ("I", {0xFEDCBA98: 0xFEDCBA98, -3: 0xFFFFFFFD}), "i32": ("i", {0xFEDCBA98: 0xFEDCBA98 - (1 << 32), -3: -3}),
}


@pytest.mark.parametrize("block", ["text", "memory"])
def test_numbers_in_bytes(tmp_path, block):
    """At odd offsets, between bytes that stay as they are."""
    base = V("t") if block == "text" else p("text_address", V("t"))
    byte = lambda at: p("text_byte", V("t"), I(at))
    checks = []

    def stored(name, value, format_, number, same):
        data = b"\0" + struct.pack("<" + format_, number) + b"\0"
        checks.append(in_order(
            p(f"{block}_set_{name}", base, I(1), value), same(p(f"{block}_get_{name}", base, I(1)))))
        checks.extend(p("equal", byte(at), I(item)) for at, item in enumerate(data))
        checks.append(in_order(p("fill_text", V("t"), I(0), I(10), I(0)), I(1)))
    for name, (format_, values) in STORED.items():
        for value, found in values.items():
            stored(name, I(value), format_, found, lambda read, found=found: p("equal", read, I(found)))
    for value in (5, -1, -(1 << 63), 0x0123456789ABCDEF, (1 << 62) + 3):
        wide = p("wide_join", I(value >> 32), I(value & 0xFFFFFFFF))
        stored("u64", wide, "q", value, lambda read, wide=wide: p("wide_equal", read, wide))
    for name, format_, value in (("f64", "d", 0.1), ("f32", "f", -2.5)):
        stored(name, Float(value), format_, value, lambda read, value=value: p("float_equal", read, Float(value)))
    check(tmp_path, "1\n", (None, Let("t", p("new_text", I(10)), in_order(show(every(*checks)), p("keep", V("t"))))))


@pytest.mark.parametrize("target, source", [
    ("text", "text"), ("memory", "memory"), ("memory", "text"), ("text", "memory")])
def test_blocks_of_bytes(tmp_path, target, source):
    at = {"text": V, "memory": lambda name: p("text_address", V(name))}
    sign = lambda left, right: If(p("less", left, right), I(1), If(p("equal", left, right), I(2), I(3)))
    compare = lambda left, right, count: sign(p(f"compare_{source}", at[source]("a"), I(left), at[source]("a"), I(right), I(count)), I(0))
    copy = {("text", "text"): "copy_text", ("memory", "memory"): "copy_memory"}.get(
        (target, source), f"copy_{source}_to_{target}")
    body = Let("a", p("new_text", I(40)), in_order(
        p(f"fill_{target}", at[target]("a"), I(1), I(38), I(0x141)), p("text_set_u8", V("a"), I(11), I(0x42)),
        p(copy, at[target]("a"), I(20), at[source]("a"), I(1), I(19)), p("text_set_u8", V("a"), I(0), I(0x3E)),
        p("text_set_u8", V("a"), I(39), I(0x3C)), p("write", V("a")), show(compare(1, 20, 19)), show(compare(1, 2, 19)),
        show(compare(2, 1, 19)), show(compare(3, 9, 0)), p("shorten_text", V("a"), I(13)), p("write", V("a")),
        show(p("length", V("a")))))
    check(tmp_path, ">" + "A" * 10 + "B" + "A" * 18 + "B" + "A" * 8 + "<2\n1\n3\n2\n>" + "A" * 10 + "BA13\n", (None, body))


def test_the_bits_of_floats(tmp_path):
    bits = 0xBFF8000000000000 - (1 << 64)
    wide = p("wide_join", I(bits >> 32), I(bits & 0xFFFFFFFF))
    check(tmp_path, "1\n", (None, show(every(
        p("wide_equal", p("bits_of_f64", Float(-1.5)), wide), p("float_equal", p("f64_of_bits", wide), Float(-1.5)),
        p("equal", p("bits_of_f32", Float(-1.5)), I(0xBFC00000)),
        p("float_equal", p("f32_of_bits", I(0xBFC00000)), Float(-1.5))))))


def test_a_file_in_parts(tmp_path):
    """Errors come back as negative numbers, and every place of the file can be read and written again."""
    path, here = Text(b"part.bin\0"), V("d")
    opened = lambda name, body, at=path: Let("d", p(name, at), in_order(*body, p("close", here)))
    whole = in_order(p("fill_text", V("t"), I(0), I(12), I(46)), show(p("read_text", here, V("t"), I(1), I(11))), p("write", V("t")))
    steps = (
        show(p("open_update", Text(b"missing.bin\0"))),
        opened("open_output", [show(p("write_text", here, Text(b"abcdefgh"), I(1), I(6)))]),
        opened("open_append", [show(p("write_memory", here, p("text_address", Text(b"XYZ\0")), I(1), I(2)))]),
        opened("open_input", [whole, show(p("read_text", here, V("t"), I(0), I(4)))]),
        opened("open_update", [
            show(p("seek", here, I(-3), I(2))), show(p("write_text", here, Text(b"--"), I(0), I(2))),
            show(p("seek", here, I(0), I(1))), show(p("seek", here, I(1), I(0))), whole,
            show(p("less", p("seek", here, I(-1), I(0)), I(0)))]))
    check(tmp_path, "-2\n6\n2\n8\n.bcdefgYZ...0\n5\n2\n7\n1\n7\n.cdef--Z....1\n",
          (None, Let("t", p("new_text", I(12)), in_order(*steps, p("keep", V("t"))))))


def test_functions_and_data_of_c(tmp_path):
    source = """
    unsigned char sum8(unsigned char a, signed char b) { return a + b; }
    short negated(short a) { return -a; }
    long long wide(unsigned long long a, int b) { return a * b; }
    double half(float a, double b) { return (a + b) / 2; }
    float third(double a) { return a / 3; }
    int count(const unsigned char *text, unsigned long size, int wanted) {
        int found = 0;
        for (unsigned long i = 0; i < size; i++) found += text[i] == wanted;
        return found;
    }
    void put(char *at, char item) { *at = item; }
    const unsigned char table[4] = {7, 8, 9, 10};
    int calls = 0;
    int next(void) { return ++calls; }
    """
    c = lambda name, parameters, result, *arguments: p(c_function(name, tuple(parameters.split()), result), *arguments)
    text = Text(b"abracadabra")
    module = compile_program(Program(((None, Let("t", p("new_text", I(3)), in_order(
        show(c("sum8", "u8 i8", "u8", I(250), I(-3))), show(c("sum8", "u8 i8", "u8", I(250), I(9))),
        show(c("negated", "i16", "i16", I(-7))), show(c("wide", "u64 i32", "u64", I(1 << 40), I(-3))),
        show(p("integer_of_float", c("half", "f32 f64", "f64", Float(2.5), Float(5.5)))),
        show(p("integer_of_float", p("float_multiply", c("third", "f64", "f32", Float(1.5)), Float(10.0)))),
        show(c("count", "text u64 i32", "i32", text, I(11), I(97))),
        show(c("count", "address u64 i32", "i32", p("add", p(c_address("table")), I(1)), I(3), I(9))),
        c("put", "text i8", None, V("t"), I(33)), p("write", V("t")),
        show(p("add", c("next", "", "i32"), p("multiply", c("next", "", "i32"), I(10))))))),)), HOST)
    outcome = execute(module, tmp_path, objects=(c_object("numbers.c", "numbers.c", source),))
    assert (outcome.status, outcome.output, outcome.growth) == (
        0, "247\n3\n7\n-3298534883328\n4\n5\n5\n1\n!\0\x0021\n", (0, 0))


def test_constants_are_static_data(tmp_path):
    body = Let("t", Text(b"hello"), Let("f", Float(2.5), Let("g", Global("same"), Let(
        "_", p("write", V("t")), show(p("identical", Call(V("g"), (V("f"),)), V("f")))))))
    outcome = run(tmp_path, ("same", L(("x",), V("x"))), (None, body))
    assert (outcome.status, outcome.output, outcome.allocations) == (0, "hello1\n" * 2, 0)


def test_deep_data_ends_without_a_stack(tmp_path):
    check(tmp_path, "1\n", UPTO, (None, Let("l", Call(Global("upto"), (I(300000),)), show(Field(V("l"), 0)))))


@pytest.mark.parametrize("taken", [(), (0,), (3,), (1, 3), (0, 1), (0, 1, 2, 3)])
@pytest.mark.parametrize("shared", [False, True])
def test_taking_an_object_apart(tmp_path, taken, shared):
    """The last owner moves the fields that it needs and drops the others."""
    made = Make(5, tuple(Make(1, (I(10 ** index),)) for index in range(4)))
    result = I(0)
    for index in taken:
        result = p("add", result, Field(V(f"part{index}"), 0))
    for index in reversed(range(4)):
        result = Let(f"part{index}", Field(V("o"), index), result)
    total = sum(10 ** index for index in taken)
    body = ("apart", L(("o",), result))
    first = Call(Global("apart"), (V("x"),))
    count = p("field_count", V("x"))
    program = Let("x", Call(Global("make"), ()), show(p("add", first, count) if shared else first))
    check(tmp_path, f"{total + 4 * shared}\n", ("make", L((), made)), body, (None, program))


def test_an_array_with_owned_fields_is_taken_apart(tmp_path):
    body = Let("a", p("new_array", I(3), Make(1, (I(7),))), Let("first", Field(V("a"), 0), Let(
        "last", Field(V("a"), 2), show(p("add", Field(V("first"), 0), Field(V("last"), 0))))))
    check(tmp_path, "14\n", (None, body))


def test_stop_ends_the_process_at_once(tmp_path):
    outcome = run(tmp_path, (None, Let("x", Stop(b"boom\n", 3), show(V("x")))))
    assert (outcome.status, outcome.output, outcome.errors) == (3, "", "boom\n")


@pytest.mark.parametrize("target", ["x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "arm64-apple-darwin"])
def test_every_target_with_owned_output_accepts_the_layer(target):
    from pcc.backend.owned_object_emit import emit_owned_object
    program = Program((UPTO, SUM, MAP, (None, show(Call(Global("sum"), (Call(Global("map"), (
        L(("x",), V("x")), Call(Global("upto"), (I(10),)))),))))), curried=True)
    assert emit_owned_object(str(compile_program(program, target)), target)


@pytest.mark.parametrize("target", ["x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "arm64-apple-darwin"])
def test_every_target_has_files_and_an_end_of_the_program(target):
    from pcc.backend.owned_object_emit import emit_owned_object
    here, text = V("d"), Text(b"part")
    uses = in_order(p("write_text", here, text, I(0), I(4)), p("seek", here, I(0), I(0)),
                    p("read_text", here, p("fill_text", text, I(0), I(4), I(46)), I(0), I(4)), p("close", here))
    program = Program((
        *((None, Let("d", p(name, Text(b"part.bin\0")), uses)) for name in ("open_input", "open_output", "open_append", "open_update")),
        ("leave", L(("n",), p("exit", p("add", V("n"), I(1))))), (None, Call(Global("leave"), (I(2),)))))
    assert emit_owned_object(str(compile_program(program, target)), target)


CAUGHT = Try(Call(Global("find"), (V("l"),)), "e", p("add", Field(V("e"), 0), I(100)))
FIND = ("find", L(("l",), Switch(V("l"), (
    (("int", 0), Raise(Make(7, (I(5), Text(b"lost"))))),
    (("tag", 1), If(p("equal", Field(V("l"), 0), I(3)), I(3),
                    p("add", Call(Global("find"), (Field(V("l"), 1),)), I(0))))))))
REPORT = ("report", L(("e",), Let("_", p("write_error", Field(V("e"), 1)), I(0))))


def test_a_raised_value_reaches_the_nearest_handler_and_drops_every_frame(tmp_path):
    main = Let("l", Call(Global("upto"), (V("n"),)), Let("kept", Text(b"kept\n"), Let(
        "r", CAUGHT, Let("_", p("write", V("kept")), Let("_", show(V("r")), show(Field(V("l"), 0)))))))
    check(tmp_path, "kept\n3\n1\nkept\n105\n1\n", UPTO, FIND, REPORT, ("main", L(("n",), main)),
          (None, Call(Global("main"), (I(5),))), (None, Call(Global("main"), (I(2),))), uncaught="report")


def test_operands_that_are_ready_are_dropped_when_a_later_one_raises(tmp_path):
    fails = Call(Global("find"), (I(0),))
    terms = (Make(1, (Text(b"a"), Make(2, (Text(b"b"), fails)))), Call(V("f"), (Text(b"c"), fails)),
             p("equal", p("length", Text(b"d")), fails), p("field_at", Make(3, (I(1),)), fails))
    body = I(0)
    for term in terms:
        body = Let("_", Try(Let("_", term, I(1)), "e", show(Field(V("e"), 0))), body)
    check(tmp_path, "5\n" * 4, FIND, (None, Let("f", Call(L(("x",), L(("a", "b"), V("x"))), (I(1),)), body)))


def test_the_success_branch_and_the_handler_are_outside_the_protection(tmp_path):
    def attempt(argument, success):
        inner = Try(argument, "e", Raise(Make(7, (p("add", Field(V("e"), 0), I(1)), I(0)))), "v", success)
        return show(Try(inner, "e", Field(V("e"), 0)))
    again = Raise(Make(7, (V("v"), I(0))))
    check(tmp_path, "6\n9\n9\n", FIND, (None, attempt(Call(Global("find"), (I(0),)), V("v"))),
          (None, attempt(I(9), again)), (None, attempt(I(9), None)))


def test_a_delayed_value_that_raised_raises_the_same_value_again(tmp_path):
    body = Delay(Let("_", p("write", Text(b"once\n")), Call(Global("find"), (I(0),))))
    twice = Try(Force(V("d")), "e", Field(V("e"), 0))
    check(tmp_path, "once\n5\n5\n", FIND, (None, Let("d", body, Let("_", show(twice), show(twice)))))


def test_arguments_beyond_a_function_that_raises_are_dropped(tmp_path):
    call = Call(V("f"), (I(1), Text(b"extra"), Text(b"more")))
    check(tmp_path, "5\n", FIND, (None, Let("f", L(("x",), Call(Global("find"), (I(0),))), Let(
        "g", Make(1, (V("f"),)), show(Try(Call(Field(V("g"), 0), call.arguments), "e", Field(V("e"), 0)))))),
          curried=True)


def test_an_uncaught_value_is_reported_and_ends_the_program(tmp_path):
    outcome = run(tmp_path, FIND, REPORT, (None, Call(Global("find"), (I(0),))), uncaught="report", failure_status=3)
    assert (outcome.status, outcome.output, outcome.errors) == (3, "", "lost")


def test_a_program_that_never_raises_has_no_tests_for_it():
    assert "raised" not in str(compile_program(Program((UPTO, (None, Call(Global("upto"), (I(3),))))), HOST))


@pytest.mark.parametrize("curried", [True, False])
def test_more_parameters_than_registers(tmp_path, curried):
    names = tuple("abcdefghijkl")
    digits = V("a")
    for name in names[1:]:
        digits = p("add", p("multiply", digits, I(3)), V(name))
    many = ("many", L(names, If(p("equal", V("a"), I(0)), digits, Call(
        Global("many"), (p("subtract", V("a"), I(1)), *(V(name) for name in names[1:]))))))
    arguments = tuple(I(index) for index in range(1, 13))
    expected = sum(value * 3 ** (12 - value) for value in range(2, 13))
    local = Let("x", I(0), Let("f", L(names, p("add", V("x"), Call(Global("many"), tuple(V(n) for n in names)))),
                               Let("g", Make(1, (V("f"),)), Call(Field(V("g"), 0), arguments))))
    check(tmp_path, f"{expected}\n" * 3, many, (None, show(Call(Global("many"), arguments))),
          (None, show(Let("f", Global("many"), Call(V("f"), arguments)))), (None, show(local)), curried=curried)


def test_a_function_without_captured_values_is_one_object(tmp_path):
    same = p("identical", Global("one"), Call(Global("one"), (Global("one"),)))
    check(tmp_path, "1\n", ("one", L(("x",), V("x"))), (None, show(same)))


def test_nothing_follows_an_operand_that_never_ends(tmp_path):
    fails = Raise(Make(7, (I(1),)))
    calls = Call(Global("last"), (Text(b"a"), Let("_", show(I(4)), fails)))
    main = Try(Let("k", Text(b"k"), Join("j", ("x",), show(V("x")), Let("r", calls, Jump("j", (V("k"),))))), "e",
               Field(V("e"), 0))
    check(tmp_path, "4\n1\n", ("last", L(("x", "y"), V("x"))), (None, show(main)))


def items(name):
    """Print the elements of a list of integers."""
    return Call(Global("items"), (V(name),))


ITEMS = ("items", L(("l",), Switch(V("l"), (
    (("int", 0), I(0)),
    (("tag", 1), Let("_", show(Field(V("l"), 0)), Call(Global("items"), (Field(V("l"), 1),))))))))


@pytest.mark.parametrize("known", [True, False])
def test_a_function_with_a_variable_number_of_arguments(tmp_path, known):
    rest = L(("a", "more"), Let("_", show(V("a")), items("more")), rest=True)
    function = Global("rest") if known else Field(Make(1, (Global("rest"),)), 0)
    calls = [Call(function, tuple(I(index) for index in range(count))) for count in (1, 2, 3, 12)]
    spread = Spread(function, Call(Global("upto"), (I(9),)))
    exact = Spread(L(("a", "b"), p("subtract", V("a"), V("b"))), Call(Global("upto"), (I(2),)))
    expected = "".join(f"{index}\n" for count in (1, 2, 3, 12) for index in range(count))
    check(tmp_path, expected + "".join(f"{index}\n" for index in range(1, 10)) + "-1\n", UPTO, ITEMS, ("rest", rest),
          *((None, call) for call in calls), (None, spread), (None, show(exact)), pair=1)


def test_a_wrong_number_of_arguments_for_a_list(tmp_path):
    for call in (Call(L(("a", "more"), V("a"), rest=True), ()), Spread(L(("a",), V("a")), I(0)),
                 Spread(L((), I(1)), Make(1, (I(1), I(0))))):
        outcome = run(tmp_path, (None, call), pair=1)
        assert (outcome.status, outcome.errors) == (2, "wrong number of arguments\n")


def test_a_captured_continuation_can_be_called_again(tmp_path):
    # Three passes through the same point; the count lives in a cell.
    body = Let("c", Make(5, (I(0), I(0))), Let("got", Capture("k", Let(
        "_", p("assign_field", V("c"), I(1), V("k")), I(10))), Let("_", show(V("got")), Let(
            "n", p("add", Field(V("c"), 0), I(1)), Let("_", p("assign_field", V("c"), I(0), V("n")), If(
                p("less", V("n"), I(3)), Call(Field(V("c"), 1), (p("add", V("got"), V("n")),)),
                Let("_", p("assign_field", V("c"), I(1), I(0)), V("n"))))))))
    check(tmp_path, "10\n11\n13\n3\n7\n", (None, show(body)), (None, show(I(7))))


def test_a_continuation_leaves_nested_calls_and_functions_stay_direct(tmp_path):
    walk = ("walk", L(("f", "w"), Switch(V("w"), (
        (("int", 0), I(0)), (("tag", 1), p("add", Call(V("f"), (Field(V("w"), 0),)),
                                           Call(Global("walk"), (V("f"), Field(V("w"), 1)))))))))
    leave = Capture("k", Call(Global("walk"), (L(("x",), If(
        p("equal", V("x"), I(3)), Call(V("k"), (I(99),)), V("x"))), V("all"))))
    deep = Capture("j", Call(Global("walk"), (L(("y",), V("y")), Call(Global("upto"), (I(3000),)))))
    module = compile_program(Program((UPTO, walk, (None, Let("all", Call(Global("upto"), (I(5),)), show(leave))),
                                      (None, show(deep))), pair=1), HOST)
    outcome = execute(module, tmp_path, 2)
    assert (outcome.status, outcome.output, outcome.growth) == (0, "99\n4501500\n" * 2, (0, 0))
    assert "next" not in str(module).split("upto")[1].split("\n}")[0]


# Functions that stop and go on. A step is 5 (value, function) or 6 (value).

def drive(steps, answers=()):
    """Print the value of each step and answer with the next of `answers`, or with 0."""
    body = Call(V("go"), (Field(V("s"), 1), p("add", V("n"), I(1))))
    answer = I(0)
    for index, value in enumerate(answers):
        answer = If(p("equal", V("n"), I(index + 1)), I(value), answer)
    return LetRec((("go", L(("f", "n"), Let("s", Call(V("f"), (answer,)), Let("_", show(Field(V("s"), 0)), Switch(
        V("s"), ((("tag", 5), body), (("tag", 6), I(0)))))))),), Call(V("go"), (steps, I(0))))


def steps(body):
    return L(("start",), Steps(body, 5, 6))


def test_a_loop_stops_in_the_middle_and_goes_on(tmp_path):
    loop = LetRec((("loop", L(("i", "sum"), If(p("equal", V("i"), I(3)), V("sum"), Call(
        V("loop"), (p("add", V("i"), I(1)), p("add", V("sum"), Suspend(Make(1, (V("i"),)))))))),),),
        Call(V("loop"), (I(0), I(0))))
    numbers = L(("l",), Switch(V("l"), ((("tag", 1), Field(V("l"), 0)),), V("l")))
    shown = LetRec((("go", L(("f", "sent"), Let("s", Call(V("f"), (V("sent"),)), Let(
        "_", show(Call(numbers, (Field(V("s"), 0),))), Switch(V("s"), (
            (("tag", 5), Call(V("go"), (Field(V("s"), 1), p("multiply", V("sent"), I(10))))), (("tag", 6), I(0)))))))),),
        Call(V("go"), (steps(p("add", loop, I(1))), I(1))))
    check(tmp_path, "0\n1\n2\n1111\n", (None, shown))


def test_rounds_without_a_stop_do_not_grow_the_stack(tmp_path):
    loop = LetRec((("loop", L(("i",), If(p("equal", V("i"), I(1000000)), V("i"), Let("_", If(
        p("equal", p("remainder", V("i"), I(400000)), I(0)), Suspend(V("i")), I(0)),
        Call(V("loop"), (p("add", V("i"), I(1)),)))))),), Call(V("loop"), (I(1),)))
    check(tmp_path, "400000\n800000\n1000000\n", (None, drive(steps(loop))))


def test_a_try_protects_every_part_of_its_body(tmp_path):
    part = Let("a", Suspend(I(1)), If(V("a"), Raise(p("add", V("a"), I(40))), Suspend(I(2))))
    body = Try(part, "e", Let("b", Suspend(V("e")), p("add", V("b"), I(100))), "v", p("add", V("v"), I(200)))
    for answers, expected in (((7, 5), "1\n47\n105\n"), ((0, 5), "1\n2\n205\n")):
        check(tmp_path, expected, (None, drive(steps(body), answers)))


def test_an_error_leaves_a_stopped_function(tmp_path):
    inner = Try(Let("a", Suspend(I(1)), Raise(V("a"))), "e", Raise(p("add", V("e"), I(1))))
    term = Try(drive(steps(Try(inner, "e", Raise(p("add", V("e"), I(1))))), (5,)), "e", show(V("e")))
    check(tmp_path, "1\n7\n", (None, term))


def test_steps_inside_of_steps_are_their_own(tmp_path):
    inner = Let("a", Call(steps(p("add", Suspend(I(10)), I(1))), (I(0),)), Let(
        "b", Suspend(Field(V("a"), 0)), Field(Call(Field(V("a"), 1), (V("b"),)), 0)))
    check(tmp_path, "10\n6\n", (None, drive(steps(inner), (5,))))


def test_a_function_that_stops_is_not_a_value():
    loop = Let("f", L(("x",), Suspend(V("x"))), Make(1, (V("f"),)))
    with pytest.raises(ValueError, match="used as a value"):
        compile_program(Program(((None, Call(steps(loop), (I(0),))),)), HOST)
