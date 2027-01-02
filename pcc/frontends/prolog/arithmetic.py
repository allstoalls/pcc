"""Arithmetic: a function for every evaluable functor, and expressions compiled in place.

Integers have 63 bits and Scryer's have no limit, so a result that needs more
ends the program with a message. It is no Prolog error, because a program that
caught it would go on with a behavior that Scryer does not have.
"""
from pcc.ir.functional import Call, Field, Float, Global, If, Int, Join, Jump, Var
from pcc.frontends.source_tree import SourceError

from .code import (
    LARGEST, VARIABLE, both, do, either, is_signal, let, negate, p, stop, switch,
)

V, I = Var, Int
OVERFLOW = "pcc: an integer needs more than 63 bits\n"
MAX_FLOAT = 1.7976931348623157e308

FLOAT_UNARY = ("sqrt", "exp", "log", "sin", "cos", "tan", "asin", "acos", "atan")
BINARY = ("+", "-", "*", "/", "//", "rem", "mod", "div", "min", "max", ">>", "<<", "/\\", "\\/", "xor", "^", "gcd", "atan2")
UNARY = ("-", "+", "abs", "sign", "\\", "float", "truncate", "floor", "ceiling", "round", "float_integer_part",
         "float_fractional_part", *FLOAT_UNARY)
CONSTANTS = {"pi": 3.141592653589793, "e": 2.718281828459045, "epsilon": 2.220446049250313e-16}
# Evaluable in Scryer, but not here.
FLOAT_FUNCTIONS = (("**", 2), ("rdiv", 2))
COMPARISONS = {"=:=": "equal", "=\\=": "not_equal", "<": "less", "=<": "less_equal", ">": "greater",
               ">=": "greater_equal"}


def overflow():
    return Call(Global("overflow"), ())


def integers(*names):
    test = p("is_integer", V(names[-1]))
    for name in reversed(names[:-1]):
        test = both(p("is_integer", V(name)), test)
    return test


def add_arithmetic(code):
    call = code.call

    def operator(name):
        return code.atom(name)

    def wrong_type(kind, value, name, arity=2):
        return call("type_error", code.atom(kind), value, operator(name), I(arity))

    def undefined(kind, name, arity=2):
        return call("evaluation_error", code.atom(kind), operator(name), I(arity))

    def define(name, parameters, body):
        code.define(f"eval {name}/{len(parameters)}", parameters, body)

    def mixed(name, exact, floating):
        """Both integers, or both as floats."""
        define(name, ("a", "b"), If(integers("a", "b"), exact, let("a", call("to_float", V("a")), let(
            "b", call("to_float", V("b")), floating))))

    def whole(name, body):
        """Only for integers."""
        define(name, ("a", "b"), If(p("is_integer", V("a")), If(
            p("is_integer", V("b")), body, wrong_type("integer", V("b"), name)), wrong_type("integer", V("a"), name)))

    def checked(name, overflows, operation, floating):
        mixed(name, If(p(overflows, V("a"), V("b")), overflow(), p(operation, V("a"), V("b"))),
              call("finite", p(floating, V("a"), V("b"))))

    code.define("overflow", (), do(call("flush"), stop(OVERFLOW)))
    code.define("to_float", ("a",), If(p("is_integer", V("a")), p("float_of_integer", V("a")), V("a")))
    code.define("finite", ("a",), If(p("float_equal", V("a"), V("a")), If(
        either(p("float_less", Float(MAX_FLOAT), V("a")), p("float_less", V("a"), Float(-MAX_FLOAT))),
        undefined("float_overflow", "is"), V("a")), undefined("undefined", "is")))
    checked("+", "sum_overflows", "add", "float_add")
    checked("-", "difference_overflows", "subtract", "float_subtract")
    checked("*", "product_overflows", "multiply", "float_multiply")
    zero = p("equal", V("b"), I(0))
    define("/", ("a", "b"), let("a", call("to_float", V("a")), let("b", call("to_float", V("b")), If(
        p("float_equal", V("b"), Float(0.0)), undefined("zero_divisor", "/"),
        call("finite", p("float_divide", V("a"), V("b")))))))
    whole("//", If(zero, undefined("zero_divisor", "//"), If(
        both(p("equal", V("b"), I(-1)), p("equal", V("a"), I(-LARGEST - 1))), overflow(),
        p("quotient", V("a"), V("b")))))
    whole("rem", If(zero, undefined("zero_divisor", "rem"), p("remainder", V("a"), V("b"))))
    code.define("modulo", ("a", "b"), let("r", p("remainder", V("a"), V("b")), If(
        either(p("equal", V("r"), I(0)), p("equal", p("less", V("r"), I(0)), p("less", V("b"), I(0)))),
        V("r"), p("add", V("r"), V("b")))))
    whole("mod", If(zero, undefined("zero_divisor", "mod"), call("modulo", V("a"), V("b"))))
    # The difference has the sign of a or is a multiple of b, so it cannot overflow.
    whole("div", If(zero, undefined("zero_divisor", "div"), If(
        both(p("equal", V("b"), I(-1)), p("equal", V("a"), I(-LARGEST - 1))), overflow(), let(
            "q", p("quotient", V("a"), V("b")), If(
                both(p("not_equal", p("remainder", V("a"), V("b")), I(0)),
                     p("not_equal", p("less", V("a"), I(0)), p("less", V("b"), I(0)))),
                p("subtract", V("q"), I(1)), V("q"))))))
    # As in Scryer, an integer that equals the float gives the float.
    for name, first in (("min", -1), ("max", 1)):
        define(name, ("a", "b"), switch(call("compare_numbers", V("a"), V("b")), (
            (("int", first), V("a")), (("int", 0), If(integers("a", "b"), V("b"), call("to_float", V("b"))))), V("b")))
    whole(">>", If(p("less", V("b"), I(0)), call("shift_up", V("a"), p("subtract", I(0), V("b"))),
                   call("shift_down", V("a"), V("b"))))
    whole("<<", If(p("less", V("b"), I(0)), call("shift_down", V("a"), p("subtract", I(0), V("b"))),
                   call("shift_up", V("a"), V("b"))))
    code.define("shift_down", ("a", "b"), p("shift_right", V("a"), If(p("greater", V("b"), I(62)), I(62), V("b"))))
    code.define("shift_up", ("a", "b"), If(p("equal", V("a"), I(0)), I(0), If(
        p("greater", V("b"), I(61)), overflow(), let("r", p("shift_left", V("a"), V("b")), If(
            p("equal", p("shift_right", V("r"), V("b")), V("a")), V("r"), overflow())))))
    whole("/\\", p("bit_and", V("a"), V("b")))
    whole("\\/", p("bit_or", V("a"), V("b")))
    whole("xor", p("bit_xor", V("a"), V("b")))
    whole("gcd", let("d", call("divisor", V("a"), V("b")), If(p("less", V("d"), I(0)), call(
        "eval -/1", V("d")), V("d"))))
    code.define("divisor", ("a", "b"), If(zero, V("a"), If(
        p("equal", V("b"), I(-1)), I(1), call("divisor", V("b"), p("remainder", V("a"), V("b"))))))
    unit = either(p("equal", V("a"), I(1)), either(p("equal", V("a"), I(0)), p("equal", V("a"), I(-1))))
    define("^", ("a", "b"), If(integers("a", "b"), If(
        p("less", V("b"), I(0)), If(p("equal", V("a"), I(0)), undefined("undefined", "is"), If(
            unit, call("power", V("a"), p("bit_and", V("b"), I(1)), I(1)), wrong_type("float", V("a"), "^"))),
        If(unit, If(either(p("equal", V("a"), I(1)), zero), I(1), If(
            p("equal", V("a"), I(0)), I(0), call("power", V("a"), p("bit_and", V("b"), I(1)), I(1)))),
           call("power", V("a"), V("b"), I(1)))),
        do(call("flush"), stop("pcc: ^ is not compiled for floats\n"))))
    # The square is needed only while more bits of the exponent follow.
    code.define("power", ("a", "b", "result"), If(p("equal", V("b"), I(0)), V("result"), let(
        "result", If(p("bit_and", V("b"), I(1)), If(p("product_overflows", V("result"), V("a")), overflow(),
                                                   p("multiply", V("result"), V("a"))), V("result")), If(
            p("equal", V("b"), I(1)), V("result"), If(
                p("product_overflows", V("a"), V("a")), overflow(), call(
                    "power", p("multiply", V("a"), V("a")), p("shift_right", V("b"), I(1)), V("result")))))))
    # A negative zero is found by its reciprocal.
    code.define("negative", ("a",), either(p("float_less", V("a"), Float(0.0)), both(
        p("float_equal", V("a"), Float(0.0)), p("float_less", p("float_divide", Float(1.0), V("a")), Float(0.0)))))

    def alone(name, exact, floating):
        define(name, ("a",), If(p("is_integer", V("a")), exact, floating))

    opposite = If(p("equal", V("a"), I(-LARGEST - 1)), overflow(), p("subtract", I(0), V("a")))
    alone("-", opposite, p("float_subtract", Float(-0.0), V("a")))
    alone("+", V("a"), V("a"))
    alone("abs", If(p("less", V("a"), I(0)), opposite, V("a")),
          If(call("negative", V("a")), p("float_subtract", Float(-0.0), V("a")), V("a")))
    alone("sign", If(p("less", V("a"), I(0)), I(-1), If(zero_of("a"), I(0), I(1))), If(
        p("float_less", V("a"), Float(0.0)), Float(-1.0), If(p("float_equal", V("a"), Float(0.0)), V("a"), Float(1.0))))
    alone("\\", p("bit_xor", V("a"), I(-1)), wrong_type("integer", V("a"), "\\", 1))
    alone("float", p("float_of_integer", V("a")), V("a"))
    limit = float(1 << 62)
    code.define("to_integer", ("a",), If(both(p("float_less", V("a"), Float(limit)), p(
        "float_less_equal", Float(-limit), V("a"))), p("integer_of_float", V("a")), overflow()))

    def rounded(name, body):
        define(name, ("a",), If(p("is_integer", V("a")), wrong_type("float", V("a"), name, 1), let(
            "t", call("to_integer", V("a")), let("f", p("float_of_integer", V("t")), body))))

    rounded("truncate", V("t"))
    rounded("floor", If(p("float_less", V("a"), V("f")), p("subtract", V("t"), I(1)), V("t")))
    rounded("ceiling", If(p("float_less", V("f"), V("a")), p("add", V("t"), I(1)), V("t")))
    rest = p("float_subtract", V("a"), V("f"))
    rounded("round", If(p("float_less_equal", Float(0.5), rest), p("add", V("t"), I(1)), If(
        p("float_less_equal", rest, Float(-0.5)), p("subtract", V("t"), I(1)), V("t"))))
    # A float of this size has no fraction.
    large = either(p("float_less_equal", Float(limit), V("a")), p("float_less_equal", V("a"), Float(-limit)))
    code.define("whole_part", ("a",), If(large, V("a"), p("float_of_integer", p("integer_of_float", V("a")))))
    define("float_integer_part", ("a",), call("whole_part", call("to_float", V("a"))))
    define("float_fractional_part", ("a",), let("a", call("to_float", V("a")), p(
        "float_subtract", V("a"), call("whole_part", V("a")))))
    code.define("compare_numbers", ("a", "b"), If(integers("a", "b"), call("order", V("a"), V("b")), call(
        "order_floats", call("to_float", V("a")), call("to_float", V("b")))))
    for name in FLOAT_UNARY:
        define(name, ("a",), call("finite", p("float_" + name, call("to_float", V("a")))))
    define("atan2", ("a", "b"), call("finite", p(
        "float_atan2", call("to_float", V("a")), call("to_float", V("b")))))


def zero_of(name):
    return p("equal", V(name), I(0))


def add_evaluation(code):
    """Evaluate a term that is only known at run time."""
    call = code.call
    cases = [(("tag", VARIABLE), call("instantiation_error", code.atom("is"), I(2)))]
    cases += [(code.atom_key(name), Float(value)) for name, value in CONSTANTS.items()]
    # Only a name present in the program can produce a dynamic functor.
    # Keep programs with just integer arithmetic free of math imports.
    for name in UNARY:
        if name in FLOAT_UNARY and name not in code.atoms:
            continue
        cases.append((code.tag(name, 1), let("a", call("eval", Field(V("t"), 0)), If(
            is_signal(V("a")), V("a"), call(f"eval {name}/1", V("a"))))))
    for name in BINARY:
        if name == "atan2" and name not in code.atoms:
            continue
        cases.append((code.tag(name, 2), let("a", call("eval", Field(V("t"), 0)), If(is_signal(V("a")), V("a"), let(
            "b", call("eval", Field(V("t"), 1)), If(is_signal(V("b")), V("b"), call(
                f"eval {name}/2", V("a"), V("b"))))))))
    for name, arity in FLOAT_FUNCTIONS:
        cases.append((code.tag(name, arity) if arity else code.atom_key(name),
                      do(call("flush"), stop(f"pcc: {name}/{arity} is not compiled\n"))))
    unknown = If(p("is_integer", V("t")), V("t"), If(p("is_float", V("t")), V("t"), call(
        "type_error", code.atom("evaluable"), code.make("/", call("name", V("t")), call("arity", V("t"))),
        code.atom("is"), I(2))))
    code.define("eval", ("t",), let("t", call("deref", V("t")), switch(V("t"), cases, unknown)))


class Expressions:
    """Compiles expressions of the program. `use` turns the name of the variable with the result into the rest."""

    def __init__(self, compiler):
        self.compiler, self.code = compiler, compiler.code

    def value(self, node, environment, use):
        """`use(name, whether it is an integer for sure)` gives the term that follows."""
        if node.kind == "integer":
            name = self.compiler.fresh("number")
            return let(name, self.compiler.integer(node), use(name, True))
        if node.kind == "float":
            name = self.compiler.fresh("number")
            return let(name, Float(node.value), use(name, False))
        if node.kind == "compound":
            key = node.value, len(node.children)
            if key in FLOAT_FUNCTIONS:
                raise SourceError(node.position, f"evaluation of {node.value}/{key[1]}",
                                  code="prolog.unsupported.rationals" if node.value == "rdiv" else
                                  "prolog.unsupported.float-functions")
            if key == ("+", 2) or key == ("-", 2) or key == ("*", 2):
                return self.value(node.children[0], environment, lambda left, left_known: self.value(
                    node.children[1], environment, lambda right, right_known: self.inline(
                        node.value, left, left_known, right, right_known, use)))
            if node.value in BINARY and key[1] == 2:
                return self.value(node.children[0], environment, lambda left, _: self.value(
                    node.children[1], environment, lambda right, _: self.checked(self.code.call(
                        f"eval {node.value}/2", V(left), V(right)), use)))
            if node.value in UNARY and key[1] == 1:
                return self.value(node.children[0], environment, lambda operand, _: self.checked(
                    self.code.call(f"eval {node.value}/1", V(operand)), use))
        if node.kind == "var" and environment.has(node.value):
            # Most variables hold an integer.
            name, join = self.compiler.fresh("number"), self.compiler.fresh("ready")
            return let(name, self.code.call("deref", environment.value(node.value)), Join(
                join, (name,), use(name, False), If(p("is_integer", V(name)), Jump(join, (V(name),)), self.checked(
                    self.code.call("eval", V(name)), lambda result, _: Jump(join, (V(result),))))))
        # Everything else is an error or a constant, which the program finds when it gets here.
        return self.compiler.build(node, environment, lambda term, _: self.checked(self.code.call("eval", term), use))

    def checked(self, term, use):
        name = self.compiler.fresh("number")
        return let(name, term, If(is_signal(V(name)), self.code.call("throw_waiting"), use(name, False)))

    def inline(self, operator, left, left_known, right, right_known, use):
        """Integers whose result fits need no call."""
        overflows, operation = {"+": ("sum_overflows", "add"), "-": ("difference_overflows", "subtract"),
                                "*": ("product_overflows", "multiply")}[operator]
        test = negate(p(overflows, V(left), V(right)))
        for name, known in ((right, right_known), (left, left_known)):
            if not known:
                test = both(p("is_integer", V(name)), test)
        result, join = self.compiler.fresh("number"), self.compiler.fresh("ready")
        return Join(join, (result,), use(result, False), If(
            test, Jump(join, (p(operation, V(left), V(right)),)), self.checked(self.code.call(
                f"eval {operator}/2", V(left), V(right)), lambda name, _: Jump(join, (V(name),)))))

    def comparison(self, node, environment, use):
        """`use` gets an integer term that tells whether the comparison holds."""
        condition = COMPARISONS[node.value]

        def compare(left, left_known, right, right_known):
            direct, general = p(condition, V(left), V(right)), p(condition, self.code.call(
                "compare_numbers", V(left), V(right)), I(0))
            unknown = [name for name, known in ((left, left_known), (right, right_known)) if not known]
            return use(If(integers(*unknown), direct, general) if unknown else direct)
        return self.value(node.children[0], environment, lambda left, left_known: self.value(
            node.children[1], environment, lambda right, right_known: compare(left, left_known, right, right_known)))
