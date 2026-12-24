"""Programs written directly in the terms of the functional middle layer."""
import pytest

from pcc.ir.functional import (
    Call, Capture, Delay, Field, Float, Force, Global, If, Int, Join, Jump, Lambda, Let, LetRec, Make, Primitive, Program,
    Raise, Special, Spread, Stop, Switch, Text, Try, Var, compile_program,
)

from .execution import HOST, UNAVAILABLE, execute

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
