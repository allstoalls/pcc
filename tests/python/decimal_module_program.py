"""decimal: conversions, errors, contexts and formats, then random operations.

An inexact power is left out: CPython's C module can round its last digit wrong.
"""

import decimal
import math
import threading
from decimal import (
    ROUND_DOWN, ROUND_UP, BasicContext, Clamped, Context, DecimalTuple, DefaultContext, DivisionByZero,
    ExtendedContext, FloatOperation, IEEEContext, Inexact, InvalidOperation, Overflow, Rounded, Subnormal, Underflow,
    getcontext, localcontext, setcontext,
)
from decimal import Decimal as D


def show(function):
    setcontext(Context(prec=28))
    try:
        text = repr(function())
    except Exception as error:
        text = type(error).__name__ + " " + str(error)
    flags = getcontext().flags
    print(ascii(text), *[signal.__name__ for signal in flags if flags[signal]])


def assign(target, name, value):
    setattr(target, name, value)
    return getattr(target, name)


def remove(target, name):
    delattr(target, name)


def trap(signal, function):
    return function(Context(prec=5, traps=[signal]))


class S(D):
    pass


class I:
    def __index__(self):
        return 5


show(lambda: D("abc"))
show(lambda: D(""))
show(lambda: D("1 2"))
show(lambda: D(" 1_000.5 "))
show(lambda: D("_1"))
show(lambda: D("1__0"))
show(lambda: D("٣.٤"))
show(lambda: D("1e5٥"))
show(lambda: D("NaN123"))
show(lambda: D("nan0012"))
show(lambda: D("-sNaN5"))
show(lambda: D("Infinity"))
show(lambda: D("-inf"))
show(lambda: D("infin"))
show(lambda: D("."))
show(lambda: D("1."))
show(lambda: D(".5"))
show(lambda: D("1e"))
show(lambda: D("+1E+5"))
show(lambda: D("1\x00"))
show(lambda: D("1e999999999999999999"))
show(lambda: D(None))
show(lambda: D((1, 2)))
show(lambda: D((2, (1,), 0)))
show(lambda: D((0, (1, 2, 10), 0)))
show(lambda: D((0, (1, "x"), 0)))
show(lambda: D((0, (1, 2), "x")))
show(lambda: D((0, (1, 2), "F")))
show(lambda: D((1, (0, 0, 2), "n")))
show(lambda: D((1, (), "N")))
show(lambda: D((0, (), 0)))
show(lambda: D((0, (0, 0), 3)))
show(lambda: D((0, 1, 3)))
show(lambda: D((0, (1, 2), 1.5)))
show(lambda: D(1j))
show(lambda: D(True))
show(lambda: D(1.1))
show(lambda: D(float("nan")))
show(lambda: D(float("-inf")))
show(lambda: D(value="5"))
show(lambda: D("5", 3))
show(lambda: D.from_float("x"))
show(lambda: D.from_float(1.5))
show(lambda: D.from_float(True))
show(lambda: D.from_number("x"))
show(lambda: D.from_number(1.5))
show(lambda: D.from_number(D(2)))
show(lambda: D(1) / D(0))
show(lambda: D(0) / D(0))
show(lambda: D(1) // 0)
show(lambda: D(0) // 0)
show(lambda: D(1) % 0)
show(lambda: D(0) % 0)
show(lambda: divmod(D(1), 0))
show(lambda: divmod(D(0), 0))
show(lambda: divmod(D("inf"), D("inf")))
show(lambda: divmod(D("inf"), D(2)))
show(lambda: D("inf") - D("inf"))
show(lambda: D("inf") * 0)
show(lambda: D("inf") / D("inf"))
show(lambda: D("inf") % 2)
show(lambda: D("inf") // D("inf"))
show(lambda: D(0) ** 0)
show(lambda: D(-1) ** D("0.5"))
show(lambda: D(2) ** D("0.5"))
show(lambda: pow(D(2), 3, 5))
show(lambda: pow(D(2), -3, 5))
show(lambda: pow(D(2), 3, 0))
show(lambda: pow(2, D(3), 5))
show(lambda: pow(D(2), 3, D("1.5")))
show(lambda: D(-1).sqrt())
show(lambda: D(-1).ln())
show(lambda: D(-1).log10())
show(lambda: D(0).ln())
show(lambda: D(0).logb())
show(lambda: D("1e30") // D(1))
show(lambda: D("1e30") % D(7))
show(lambda: D("sNaN") + 1)
show(lambda: D("sNaN") == 1)
show(lambda: D("sNaN") < 1)
show(lambda: D("NaN") < 1)
show(lambda: D("NaN") == 1)
show(lambda: D("NaN") > D("inf"))
show(lambda: D(1) < 1.5)
show(lambda: D(1) == 1.0)
show(lambda: D(1) == 1 + 0j)
show(lambda: hash(D("sNaN")))
show(lambda: hash(D("inf")))
show(lambda: hash(D("-inf")))
show(lambda: (hash(D("1.5")), hash(1.5)))
show(lambda: (hash(D("1e100")), hash(10 ** 100)))
show(lambda: int(D("nan")))
show(lambda: int(D("inf")))
show(lambda: int(D("-1.9")))
show(lambda: float(D("sNaN")))
show(lambda: float(D("nan")))
show(lambda: float(D("-nan")))
show(lambda: float(D("-inf")))
show(lambda: complex(D("1.5")))
show(lambda: round(D("nan")))
show(lambda: round(D("inf")))
show(lambda: round(D("2.5")))
show(lambda: round(D("2.567"), 2))
show(lambda: round(D("2.567"), -1))
show(lambda: round(D("2.5"), "x"))
show(lambda: round(D("2.5"), None))
show(lambda: round(D("2.5"), 1.5))
show(lambda: math.floor(D("nan")))
show(lambda: math.ceil(D("inf")))
show(lambda: math.floor(D("-1.5")))
show(lambda: math.ceil(D("-1.5")))
show(lambda: math.trunc(D("-1.5")))
show(lambda: D("nan").as_integer_ratio())
show(lambda: D("inf").as_integer_ratio())
show(lambda: D("-1.25").as_integer_ratio())
show(lambda: D("0.00").as_integer_ratio())
show(lambda: D("-1.250").as_tuple())
show(lambda: D("nan12").as_tuple())
show(lambda: D("inf").as_tuple())
show(lambda: D(1).quantize("x"))
show(lambda: D(1).quantize(D("0.01")))
show(lambda: D("1.005").quantize(D("0.01"), ROUND_UP))
show(lambda: D("1.005").quantize(D("0.01"), "x"))
show(lambda: D("1.005").quantize(D("0.01"), rounding=5))
show(lambda: D("1e27").quantize(D("0.01")))
show(lambda: D("inf").quantize(D("1")))
show(lambda: D("1.5").to_integral_value("x"))
show(lambda: D("1.5").to_integral_value(ROUND_DOWN))
show(lambda: D("1.5").to_integral())
show(lambda: D("1.5").to_integral_exact())
show(lambda: D("1.5").to_integral_exact(rounding=ROUND_UP))
show(lambda: D(1).compare("x"))
show(lambda: D(1).compare(1.5))
show(lambda: D(1).compare(2))
show(lambda: D(1).fma(2, 3))
show(lambda: D(1).fma(2, "x"))
show(lambda: D(1).fma(D("inf"), 0))
show(lambda: D(0).fma(D("inf"), 0))
show(lambda: D(1).same_quantum(2))
show(lambda: D(1).scaleb(5))
show(lambda: D(1).scaleb(D("1.5")))
show(lambda: D(1).scaleb(10 ** 10))
show(lambda: D(12345).shift(2))
show(lambda: D(12345).shift(100))
show(lambda: D(12345).rotate(2))
show(lambda: D(12345).rotate(D("1.5")))
show(lambda: D("1e5").to_eng_string())
show(lambda: D(1).logical_and(2))
show(lambda: D(1).logical_and(1))
show(lambda: D(1).logical_invert())
show(lambda: D(1).number_class())
show(lambda: D("-0").number_class())
show(lambda: D(1).radix())
show(lambda: D("1.200").normalize())
show(lambda: D(1).next_plus())
show(lambda: D(1).next_minus())
show(lambda: D(1).next_toward(2))
show(lambda: D(1).remainder_near(0))
show(lambda: D(10).remainder_near(D("0.3")))
show(lambda: D("1e30").remainder_near(D("0.3")))
show(lambda: D(1).copy_sign("x"))
show(lambda: D(1).copy_sign(-2))
show(lambda: (D(1).copy_abs(), D(-1).copy_negate()))
show(lambda: (D(1).adjusted(), D("inf").adjusted()))
show(lambda: (D(1).is_normal(), D("1e-999999").is_subnormal()))
show(lambda: (D(1).compare_total(D(1)), D(1).compare_total_mag(-2)))
show(lambda: D(1).exp())
show(lambda: D(-100000000).exp())
show(lambda: D("1.5").ln())
show(lambda: D(10).log10())
show(lambda: format(D("1234.5"), "x"))
show(lambda: format(D("1234.5"), "n"))
show(lambda: format(D("1234.5"), ",n"))
show(lambda: format(D("1234567.891"), ",.2f"))
show(lambda: format(D("1234567.891"), "_.2f"))
show(lambda: format(D("1234567.891234"), ",.6_f"))
show(lambda: format(D("1234567.891"), "020,.2f"))
show(lambda: format(D("1234567.891"), "<020"))
show(lambda: format(D("1234567.891"), "*^20"))
show(lambda: format(D("1234567.891"), "+e"))
show(lambda: format(D("0.00000001"), "g"))
show(lambda: format(D("0.5"), ".0%"))
show(lambda: format(D("inf"), "010"))
show(lambda: format(D("-nan12"), "*>10"))
show(lambda: format(D("nan"), "%"))
show(lambda: format(D("-0.001"), "z.1f"))
show(lambda: format(D("1"), "#.0f"))
show(lambda: format(D("1.5"), ""))
show(lambda: format(D("1.5"), 5))
show(lambda: format(D("1.5"), ".f"))
show(lambda: "{:10.3}".format(D("1234.5")))
show(lambda: f"{D('1.5'):>10}")
show(lambda: "%s %r %d" % (D("1.5"), D("1.5"), D("1.5")))
show(lambda: "%.2f" % D("1.555"))
show(lambda: Context(prec=0))
show(lambda: Context(prec=1.5))
show(lambda: Context(prec=10 ** 30))
show(lambda: Context(prec=I()))
show(lambda: Context(Emin=1))
show(lambda: Context(Emax=-1))
show(lambda: Context(clamp=2))
show(lambda: Context(capitals=2))
show(lambda: Context(rounding="x"))
show(lambda: Context(rounding=5))
show(lambda: Context(traps=["x"]))
show(lambda: Context(traps=5))
show(lambda: Context(traps={}))
show(lambda: Context(traps={Overflow: 1}))
show(lambda: Context(flags=[Inexact, Overflow]))
show(lambda: Context(traps=[Inexact, Overflow]))
show(lambda: Context(traps=()))
show(lambda: Context(1, 2))
show(lambda: Context(5, ROUND_UP, -10, 10, 0, 1, [Inexact], [Overflow]))
show(lambda: Context())
show(lambda: DefaultContext)
show(lambda: BasicContext)
show(lambda: ExtendedContext)
show(lambda: assign(Context(), "prec", 0))
show(lambda: assign(Context(), "foo", 1))
show(lambda: assign(Context(), "flags", {}))
show(lambda: assign(Context(), "flags", 5))
show(lambda: assign(Context(), "flags", [Inexact]))
show(lambda: assign(Context(), "traps", {Inexact: 1}))
show(lambda: remove(Context(), "prec"))
show(lambda: remove(Context(), "foo"))
show(lambda: (Context().Etiny(), Context().Etop()))
show(lambda: type(Context().flags).__name__)
show(lambda: trap(Inexact, lambda c: c.divide(1, 3)))
show(lambda: trap(Rounded, lambda c: c.divide(1, 3)))
show(lambda: trap(Subnormal, lambda c: c.create_decimal("1e-1000002")))
show(lambda: trap(Underflow, lambda c: c.create_decimal("1.23456e-1000002")))
show(lambda: trap(Clamped, lambda c: c.create_decimal("0e-2000000")))
show(lambda: trap(Overflow, lambda c: c.create_decimal("1e2000000")))
show(lambda: trap(FloatOperation, lambda c: c.create_decimal(1.5)))
show(lambda: trap(FloatOperation, lambda c: (setcontext(c), D(1) < 1.5)))
show(lambda: trap(FloatOperation, lambda c: (setcontext(c), D(1) == 1.5)))
show(lambda: trap(FloatOperation, lambda c: (setcontext(c), D(1.5))))
show(lambda: trap(InvalidOperation, lambda c: c.create_decimal("x")))
show(lambda: trap(InvalidOperation, lambda c: c.create_decimal(" 1")))
show(lambda: trap(InvalidOperation, lambda c: c.create_decimal("1_0")))
show(lambda: trap(InvalidOperation, lambda c: c.create_decimal("NaN1234567")))
show(lambda: trap(InvalidOperation, lambda c: c.divide_int(10 ** 6, 1)))
show(lambda: trap(InvalidOperation, lambda c: c.remainder(10 ** 6, 1)))
show(lambda: trap(InvalidOperation, lambda c: c.divmod(10 ** 6, 1)))
show(lambda: trap(InvalidOperation, lambda c: c.power(0, 0)))
show(lambda: trap(InvalidOperation, lambda c: c.power(2, 3, 0)))
show(lambda: trap(InvalidOperation, lambda c: c.quantize(10 ** 6, D("0.1"))))
show(lambda: trap(InvalidOperation, lambda c: c.logical_or(2, 1)))
show(lambda: trap(DivisionByZero, lambda c: c.divide(1, 0)))
show(lambda: trap(DivisionByZero, lambda c: c.divide_int(1, 0)))
show(lambda: trap(DivisionByZero, lambda c: c.divmod(1, 0)))
show(lambda: trap(DivisionByZero, lambda c: c.logb(0)))
show(lambda: trap(DivisionByZero, lambda c: c.power(0, -1)))
show(lambda: Context(prec=5, traps=[]).divide(1, 0))
show(lambda: Context(prec=5, traps=[]).divide(0, 0))
show(lambda: Context(prec=5, traps=[]).create_decimal("x"))
show(lambda: Context().add(1, "x"))
show(lambda: Context().add("x", 1))
show(lambda: Context().canonical(1))
show(lambda: Context().canonical(D(1)))
show(lambda: Context().is_canonical(1))
show(lambda: Context().is_canonical(D(1)))
show(lambda: Context().compare(1, "x"))
show(lambda: Context().divmod(1, None))
show(lambda: Context().power(2, "x"))
show(lambda: Context().power(2, 3, "x"))
show(lambda: Context().power(a=2, b=3, modulo=5))
show(lambda: Context().minus(-3))
show(lambda: Context().sqrt(2))
show(lambda: Context().exp(1))
show(lambda: Context().ln(2))
show(lambda: Context().log10(2))
show(lambda: Context().logb(2000))
show(lambda: Context().to_eng_string(D("1e5")))
show(lambda: Context().to_sci_string(D("1e5")))
show(lambda: Context().to_sci_string("x"))
show(lambda: Context().to_integral_exact(D("1.5")))
show(lambda: Context().number_class("x"))
show(lambda: Context().number_class(D(1)))
show(lambda: Context().radix())
show(lambda: Context().create_decimal(None))
show(lambda: Context().create_decimal(1.5))
show(lambda: Context().create_decimal())
show(lambda: Context(prec=5).create_decimal_from_float(3.1415926535))
show(lambda: Context().create_decimal_from_float("x"))
show(lambda: Context().copy())
show(lambda: setcontext(5))
show(lambda: setcontext(None))
show(lambda: localcontext(5))
show(lambda: localcontext(foo=1))
show(lambda: localcontext(prec="x"))
show(lambda: localcontext(prec=0))
show(lambda: localcontext(prec=5).__enter__())
show(lambda: localcontext(Context(prec=7), prec=5, rounding=ROUND_UP).__enter__())
show(lambda: localcontext(traps=[Inexact]).__enter__())
show(lambda: localcontext(None).__enter__().prec)
show(lambda: IEEEContext(33))
show(lambda: IEEEContext(0))
show(lambda: IEEEContext(128))
show(lambda: IEEEContext(1024))
show(lambda: (S("1.5"), repr(S("1.5")), S("1.5") + 1, type(S("1.5") + 1).__name__))
show(lambda: type(S.from_float(1.5)).__name__)
show(lambda: type(S(1).copy_abs()).__name__)
show(lambda: type(+S(1)).__name__)
show(lambda: (str(D("1E+5")), str(D("1e-7")), str(D("0e-7")), str(D("0E+3"))))
show(lambda: (D("0e-10").to_eng_string(), D("0E+3").to_eng_string(), D("12e4").to_eng_string()))
show(lambda: (bool(D(0)), bool(D("0.1")), bool(D("nan"))))
show(lambda: (-D(0), +D("-0"), abs(D("-0"))))
show(lambda: D(1).__reduce__())
show(lambda: (decimal.__name__, decimal.HAVE_THREADS, decimal.HAVE_CONTEXTVAR, decimal.SPEC_VERSION))
show(lambda: (decimal.MAX_PREC, decimal.MAX_EMAX, decimal.MIN_EMIN, decimal.MIN_ETINY, decimal.IEEE_CONTEXT_MAX_BITS))
show(lambda: DecimalTuple(1, 2, 3))
show(lambda: DecimalTuple.__module__)
show(lambda: [c.__mro__[1].__name__ for c in (
    Clamped, DivisionByZero, Inexact, Overflow, Rounded, Underflow, InvalidOperation, Subnormal, FloatOperation)])
show(lambda: (D.__module__, Context.__module__, Inexact.__module__))
show(lambda: (max(D(1), D(2)), sum([D("0.1")] * 10)))
show(lambda: (D(10) ** 20, D(10) ** (-3), D("1.1") ** 10, D(2) ** (-1)))
show(lambda: (1 / D(3), 2 ** D(3), 5 // D(3), 5 % D(3), divmod(5, D(3))))
show(lambda: D("1e-999999") / 10 ** 30)


print(isinstance(1, D), isinstance(D(1), D), issubclass(S, D), D.__name__, decimal.Decimal is D)

class Money(D):
    """Each of its operations takes one operand and gives Money."""

    def __new__(cls, value, unit="EUR"):
        self = super().__new__(cls, value)
        self.unit = unit
        return self

    def __str__(self):
        return super().__str__() + " " + self.unit

    def __add__(self, other):
        return Money(super().__add__(other))

    def __sub__(self, other):
        return Money(super().__sub__(other))

    def __neg__(self):
        return Money(super().__neg__())

    def quantize(self, exp):
        return Money(super().quantize(exp))

    def __eq__(self, other):
        return isinstance(other, Money) and super().__eq__(other)

    __hash__ = D.__hash__


money = Money("3.50")
print(money, repr(money), money + 1, money - 1, 1 + money, 1 - money, -money, money * 2, type(money / 2).__name__)
print(money.unit, money == D("3.5"), D("3.5") == money, money == Money("3.5"), Money(2, "USD"), round(money, 1), money.sqrt())
print(money.quantize(D(1)), money.__reduce__()[1], float(money), abs(-money), money ** 2, money.normalize(), hash(money) == hash(3.5))
print(getcontext().subtract(money, 1), getcontext().quantize(money, D(1)), getcontext().abs(money), f"{money}|{money:.1f}")

# More digits than sys.get_int_max_str_digits() allows in an int
nines, wide = D("9" * 5000), Context(prec=5200)
for value in (wide.add(nines, 1), wide.multiply(nines, 7), wide.divide(nines, 13), D(10 ** 5000 + 7), wide.power(2, 17000)):
    print(len(str(value)), hash(value), str(value)[:30], str(value)[-10:])
print(int(nines) == 10 ** 5000 - 1, nines.as_integer_ratio()[1], round(nines) % 10 ** 9, nines == 10 ** 5000 - 1)

# The flags, the traps and a context for each thread
context = Context(prec=5, traps=[])
setcontext(context)
print(getcontext() is context, context.flags, context.flags == context.traps, len(context.flags))
print(context.divide(1, 3), context.flags[Inexact], context.traps[Inexact])
print(context.flags.get("x"), Inexact in context.flags)
show(lambda: context.flags["x"])
print(list(context.flags), context.flags.copy() == dict(context.flags))
context.clear_flags()
context.traps[Inexact] = True
print(context)
try:
    context.divide(1, 3)
except Inexact as error:
    print(error, error.args)
context.clear_traps()
print(context, context.copy(), context.copy().flags is context.flags)
setcontext(Context(prec=6))
with localcontext() as inner:
    inner.prec += 3
    print(D(1) / 3, getcontext().prec)
print(D(1) / 3, getcontext() is inner)
seen = []


def work():
    seen.append(getcontext().prec)
    getcontext().prec = 3
    seen.append(str(D(1) / 7))


thread = threading.Thread(target=work)
thread.start()
thread.join()
print(seen, D(1) / 7)
total = D(0)
for number in range(1, 200):
    total += D(1) / number
print(total, sorted([D("2.5"), D(1), D("-3")]), {D("1.0"): "a"}[1], D("1.10").compare_total(D("1.1")))

state = 7


def rand(n):
    global state
    state = (state * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
    return (state >> 33) % n


def pick(choices):
    return choices[rand(len(choices))]


def digits(most):
    n = 1 + rand(most)
    kind = rand(6)
    if kind == 0:
        return "9" * n
    if kind == 1:
        return "1" + "0" * (n - 1)
    if kind == 2:
        return "5" + "0" * (n - 1)
    return "".join([str(rand(10)) for _ in range(n)])


SPECIAL = ["NaN", "-NaN123", "sNaN", "sNaN7", "Infinity", "-Infinity", "0", "-0", "0E+5", "-0E-7", "1", "-1", "2",
           "0.5", "10", "1E+20", "-1E-20", "9.99E+30", "1E-40"]


def number():
    if rand(8) == 0:
        return D(pick(SPECIAL))
    text = digits(pick([3, 8, 20, 40]))
    if rand(2):
        at = rand(len(text) + 1)
        text = text[:at] + "." + text[at:]
    if rand(3) == 0:
        text += "E" + str(rand(pick([5, 40, 400])) - rand(pick([5, 40, 400])))
    return D(("-" if rand(3) == 0 else "") + text)


ROUNDINGS = ["ROUND_DOWN", "ROUND_HALF_UP", "ROUND_HALF_EVEN", "ROUND_CEILING", "ROUND_FLOOR", "ROUND_UP",
             "ROUND_HALF_DOWN", "ROUND_05UP"]
UNARY = ["abs", "canonical", "copy_abs", "copy_decimal", "copy_negate", "create_decimal", "exp", "is_canonical",
         "is_finite", "is_infinite", "is_nan", "is_normal", "is_qnan", "is_signed", "is_snan", "is_subnormal", "is_zero",
         "ln", "log10", "logb", "logical_invert", "minus", "next_minus", "next_plus", "normalize", "number_class", "plus",
         "sqrt", "to_eng_string", "to_integral_exact", "to_integral_value", "to_sci_string"]
BINARY = ["add", "subtract", "multiply", "divide", "divide_int", "remainder", "remainder_near", "divmod", "compare",
          "compare_signal", "compare_total", "compare_total_mag", "copy_sign", "max", "max_mag", "min", "min_mag",
          "next_toward", "quantize", "same_quantum", "scaleb", "shift", "rotate", "logical_and", "logical_or",
          "logical_xor", "add", "subtract", "multiply", "divide", "power"]
OTHER = ["fma", "powmod", "str", "hash", "int", "float", "tuple", "ratio", "format", "operators", "round"]
TYPES = ["", "e", "E", "f", "F", "g", "G", "n", "%"]


def specifier():
    text = pick(["", "", "*<", ">", "^", "=", "_="]) + pick(["", "+", "-", " "]) + pick(["", "", "z"]) + pick(["", "", "#"])
    text += pick(["", "0", "5", "30", "012"]) + pick(["", ",", "_"]) + pick(["", ".0", ".3", ".10", ".5_", ".,", "."])
    return text + pick(TYPES)


def shown(value):
    if isinstance(value, float) and value != value:
        return "nan"
    return repr(value)


for trial in range(1500):
    context = Context(prec=pick([1, 3, 9, 16, 28, 50]), rounding=pick(ROUNDINGS), Emin=pick([-999999, -383, -10, -50]),
                      Emax=pick([999999, 384, 10, 50]), capitals=rand(2), clamp=rand(2), flags=[],
                      traps=[] if rand(4) else [InvalidOperation, DivisionByZero])
    setcontext(context)
    context = getcontext()
    kind = rand(10)
    a, b, c = number(), number(), number()
    if kind < 3:
        name = pick(UNARY)
        if name in ("exp",) and a.is_finite() and a.adjusted() > 6:
            a = b.copy_abs().scaleb(0) if b.adjusted() < 3 else D(3)
        arguments = (a,)
    elif kind < 8:
        name = pick(BINARY)
        if name == "power":
            context.prec = 50
            a, b = D(rand(2000) - 1000).scaleb(-rand(3)), D(rand(8))
        elif name in ("shift", "rotate", "scaleb") and rand(5):
            b = D(rand(20) - 10)
        elif name.startswith("logical") and rand(5):
            a, b = D(pick(["0", "1", "10110", "111"])), D(pick(["0", "1", "1101", "100"]))
        elif name == "quantize" and rand(5):
            b = D("1E" + str(rand(12) - 8))
        arguments = (a, b)
    else:
        name = pick(OTHER)
        arguments = (a, b, c)
    try:
        if len(arguments) < 3:
            result = getattr(context, name)(*arguments)
        elif name == "fma":
            result = context.fma(a, b, c)
        elif name == "powmod":
            arguments = (D(rand(10 ** 9)), D(rand(50)), D(rand(10 ** 6)))
            result = context.power(*arguments)
        elif name == "str":
            result = str(a), repr(b), "%s" % c
        elif name == "hash":
            result = "nan" if a.is_nan() and not a.is_snan() else hash(a) if abs(a.adjusted()) < 500 else 0
        elif name == "int":
            result = int(a) if abs(a.adjusted()) < 500 else 0
        elif name == "float":
            result = float(a), bool(a)
        elif name == "tuple":
            result = a.as_tuple()
        elif name == "ratio":
            result = a.as_integer_ratio() if abs(a.adjusted()) < 100 else 0
        elif name == "format":
            arguments = (a, specifier())
            result = format(*arguments)
        elif name == "operators":
            result = a == b, a != b, a + b, a - 3, 3 * a, a // 7, a % 7, -a, +a, abs(b), a < c, a >= c
        else:
            n = rand(8) - 3
            arguments = (a, n)
            result = round(a, n), round(a)
        text = shown(result)
    except Exception as error:
        text = type(error).__name__ + " " + str(error)
    flags = [signal.__name__ for signal in context.flags if context.flags[signal]]
    print(trial, name, *[str(x) for x in arguments], context.prec, context.rounding, "=>", text, *flags)
