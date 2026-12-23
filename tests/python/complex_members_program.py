"""Attributes, methods and formatting of complex, and format errors of subclasses."""


class Half(float):
    pass


class Count(int):
    pass


class Label(str):
    pass


def attempt(action, *args):
    try:
        return repr(action(*args))
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


value = 1.5 - 2j
print(value.real, value.imag, value.conjugate(), value.__complex__(), value.__getnewargs__())
print(value.__add__(1), value.__radd__(2.5), value.__sub__(1j), value.__rsub__(1), value.__mul__(2), value.__rmul__(2))
print(value.__truediv__(2), value.__rtruediv__(5), value.__pow__(2), value.__rpow__(1), value.__add__("x"))
print(value.__eq__(1.5 - 2j), value.__ne__(1), value.__eq__("x"), value.__lt__(1), value.__ge__(1j))
print(value.__neg__(), value.__pos__(), (3 + 4j).__abs__(), 0j.__bool__(), value.__hash__() == hash(value),
      value.__repr__())
print(complex.conjugate(value), complex.__add__(value, 1), complex.__format__(value, ".1f"))
print(attempt(lambda: complex.conjugate(1.5)), attempt(lambda: complex.__add__(1, 1j)), sep="\n")
bound = value.conjugate
print(bound(), getattr(value, "missing", "none"), hasattr(value, "real"), hasattr(value, "__int__"))
print(attempt(setattr, value, "real", 1))

for spec in ("", ".2f", "10.1f", "+.3g", " .1f", "<14", "*^16", "e", ".3", "n", "G", "#.0f", ",.1f", "z.0f"):
    print([format(item, spec) for item in (value, 2j, -0.0 + 1j, 0j, 1e20 + 1e-7j, complex("nan"), complex("inf-infj"))])
for spec in ("d", "%", "s", "010", "=10", ".2q!"):
    print(attempt(format, value, spec))
print(f"{value:.3f} {value!r:>10} {value}", "{:.1e}".format(value), "%s" % value)

for item in (Half(1.5), Count(3), Label("x"), True, 1.5, 3, "x"):
    print(attempt(format, item, "q"), attempt(format, item, "d!"))
zeros = [0j, -0j, 1j, complex(0, float("nan"))]
print([bool(z) for z in zeros], [1 if z else 0 for z in zeros], not zeros[0])
