import json
import math
import struct

from scalarprobe import Complex, Double, Letters, Measure, Octets, Pair, Row, Whole, rich_compare, rich_compare_bool


def attempt(action, *args):
    try:
        return repr(action(*args))
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


# The C comparison hands back what the operand answered, not its truth.
low, high = Pair(1, 5), Pair(2, 4)
print([rich_compare(low, high, op) for op in range(6)])
print(rich_compare(1, 2, 0), rich_compare([1], [1], 2), rich_compare(low, 3, 2), rich_compare(low, 3, 3))
print(attempt(rich_compare, low, 3, 0))
print(attempt(rich_compare, 1, "a", 4))
print(rich_compare_bool(low, low, 2), rich_compare_bool(low, low, 3), rich_compare_bool(low, Pair(1, 5), 2),
      rich_compare_bool(low, Pair(2, 6), 2))
print(attempt(rich_compare_bool, low, high, 0))
nan = float("nan")
print(rich_compare(nan, nan, 2), rich_compare_bool(nan, nan, 2), rich_compare_bool(nan, nan, 3))

# Special methods and slices ask a C type too.
two = Whole(2)
print(round(two), round(two, 3), round(two, None))
items, row, text = [0, 1, 2, 3, 4], (0, 1, 2, 3, 4), "abcde"
print(items[two], row[two], text[two], items[two:], row[:two], text[::two], b"abcde"[two:Whole(4)], b"abcde"[::two])
items[two:Whole(4)] = ["x"]
print(items, "ab" * two, two * [7])
del items[:two]
print(items)
print(attempt(lambda: row[Double(1.0)]), attempt(lambda: row[Double(1.0):]), sep="\n")
for sequence in (items, text, b"abcde"):
    print(attempt(lambda: sequence[Double(1.0):]), attempt(lambda: sequence[::Double(1.0)]))
print(b"<%b> <%s>" % (Whole(0x4241), Whole(0x4443)), attempt(lambda: b"%b" % low))

# An instance of a C type below float is a float to float's own methods.
number = Double(2.25)
print(number, math.floor(number), math.ceil(number), math.trunc(number), round(number), round(number, 1),
      math.isnan(number), math.pow(number, 2), math.hypot(number, 3), math.fsum([number, number]),
      math.isclose(number, 2.25), math.copysign(number, -1), math.log(Double(1.0)))
print(number.is_integer(), number.as_integer_ratio(), number.hex(), number.conjugate(), number.real, number.imag,
      float.__add__(number, 1), float.__neg__(number), float.__repr__(number), format(number, ".3f"))
print(number + 1, 1.0 + number, 1 + number)

# complex takes such a float by its value, before the type is asked.
print(1j + number, type(1j + number).__name__, 1j - number, 1j * number, 1j / number, 1j ** number)
print(1j == number, 2.25 + 0j == number, 1j != number, attempt(lambda: 1j < number))

# The numbers of a second base do not reach a type below str.
measure, letters = Measure(), Letters("text")
print(abs(measure), float(measure), math.sqrt(measure), attempt(math.trunc, measure))
print(letters, len(letters), letters.upper(), [base.__name__ for base in Letters.__mro__])
for action in (abs, float, math.sqrt, math.floor, math.isnan, math.trunc, math.factorial, round, lambda o: -o,
               lambda o: [1][o], lambda o: "ab"[o], lambda o: (1,)[o], lambda o: [1][o:], lambda o: 1 + o,
               lambda o: range(o), lambda o: math.pow(o, 2), lambda o: math.gcd(o, 2)):
    print(attempt(action, letters))
print(attempt(math.sqrt, low), attempt(math.trunc, low))
octets, grown, buffer = Octets(b"raw"), [1], bytearray(b"<")
kept, held = grown, buffer
print(-measure, +measure, ~measure, 1 + measure, measure * 2)
for action in (lambda o: -o, lambda o: +o, lambda o: ~o, abs):
    print(attempt(action, letters), attempt(action, octets), sep="\n")
buffer += octets
grown += letters
print(buffer, buffer is held, grown, grown is kept, octets + b">", b"<" + octets, attempt(lambda: 1 + octets))
buffer *= Whole(2)
grown *= two
print(buffer, buffer is held, len(grown), grown is kept)
buffer += measure
grown *= measure
print(buffer, grown, len(held), len(kept))

# Library functions take a C type below str or float by the value it holds.
print("text and more".startswith(letters), "more text".endswith((letters, "x")), "more".startswith(letters))
print(attempt(open, Letters("/nonexistent/x")), json.dumps([letters, number, {letters: number}]))
print(attempt(json.dumps, low), attempt(struct.pack, "<i", low), struct.pack("<i", two))
print(list(reversed(Row())), attempt(reversed, low), attempt(object.__format__, low, "x"))

value = Complex(1.5, -2)
print(value, value.real, value.imag, value.conjugate(), complex(value), type(complex(value)).__name__)
print(value + 1, 1 + value, value * value, value - 1j, value / 2, value ** 2, -value, +value, abs(Complex(3, 4)),
      bool(Complex(0, 0)), value == 1.5 - 2j, hash(value) == hash(1.5 - 2j))
for spec in ("", ".2f", "10.1f", "+.3g", "<14", "*^16", "e", ".3", "n", "E"):
    print(repr(format(value, spec)), repr(format(1.5 - 2j, spec)), repr(format(2j, spec)))
for spec in ("d", "%", "s", "010", "=10"):
    print(attempt(format, value, spec), attempt(format, 1j, spec), sep="\n")


# isinstance() with a number type finds it among the bases of a C type, in a
# condition too, and the branch reads the object as that number.
def described(o):
    if isinstance(o, complex):
        return "complex", o * 2
    elif isinstance(o, int):
        return "int", o + 1
    elif isinstance(o, float):
        return "float", float(o) + 1.5, float.__repr__(o)
    return "other",


for each in (number, two, value, letters, low, 2.5, True):
    print(isinstance(each, float), isinstance(each, int), isinstance(each, complex), isinstance(each, (int, float)),
          isinstance(each, str), described(each))
