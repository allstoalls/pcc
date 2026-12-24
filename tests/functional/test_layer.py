"""Programs written directly in the terms of the functional middle layer."""
import pytest

from pcc.ir.functional import (
    Call, Delay, Field, Float, Force, Global, If, Int, Join, Jump, Lambda, Let, LetRec, Make, Primitive, Program,
    Special, Stop, Switch, Text, Var, compile_program,
)
from pcc.ir.functional.lifting import TooManyParameters

from .execution import HOST, UNAVAILABLE, execute

pytestmark = pytest.mark.skipif(UNAVAILABLE is not None, reason=str(UNAVAILABLE))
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
    assert "pcc_rt_managed_ref_store" not in str(module)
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
    with pytest.raises(TooManyParameters):
        compile_program(Program((("f", L(tuple("abcdefgh"), V("a"))),)), HOST)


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


def test_texts_arrays_and_mutation(tmp_path):
    body = Let("a", p("new_array", I(3), Text(b"x")), Let("_", p("assign_field", V("a"), I(1), Text(b"abc")), Let(
        "_", p("copy_text", p("field_at", V("a"), I(1)), I(1), Text(b"QR"), I(0), I(2)), Let(
            "_", p("write", p("field_at", V("a"), I(1))), show(p("add", p("length", V("a")),
                                                               p("text_byte", p("field_at", V("a"), I(1)), I(2))))))))
    check(tmp_path, "aQR85\n", (None, body))


def test_stop_ends_the_process_at_once(tmp_path):
    outcome = run(tmp_path, (None, Let("x", Stop(b"boom\n", 3), show(V("x")))))
    assert (outcome.status, outcome.output, outcome.errors) == (3, "", "boom\n")


@pytest.mark.parametrize("target", ["x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "arm64-apple-darwin"])
def test_every_target_with_owned_output_accepts_the_layer(target):
    from pcc.backend.owned_object_emit import emit_owned_object
    program = Program((UPTO, SUM, MAP, (None, show(Call(Global("sum"), (Call(Global("map"), (
        L(("x",), V("x")), Call(Global("upto"), (I(10),)))),))))), curried=True)
    assert emit_owned_object(str(compile_program(program, target)), target)
