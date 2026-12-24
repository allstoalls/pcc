# _pydecimal, decimal in Python, against the module programs use.
import _pydecimal as p, decimal as d
for module in (p, d):
    D = module.Decimal
    with module.localcontext(prec=30) as context:
        print(D(1) / D(7), D(2).sqrt(), D(3).exp(), D(10).ln(), D("1e5") ** D("0.5"), D("-7") % 3, D(7) // D(-2), context.prec, context.flags[module.Inexact])
    for text in ("1.2345", "-0", "Infinity", "NaN12", "1E+20", "0.000001234"):
        value = D(text); print(repr(value), value.as_tuple(), format(value, ".3f") if value.is_finite() else str(value), value.is_signed(), value.adjusted() if value.is_finite() and value else "-", value.number_class())
    print(D("1.25").quantize(D("0.1")), D("1.25").quantize(D("0.1"), rounding=module.ROUND_UP), D("3.14").as_integer_ratio(), hash(D(5)) == hash(5), D(5) == 5, D("1.10").normalize(), D("12345.678").to_eng_string(), round(D("2.5")), D.from_float(0.1))
    print(format(D("1234567.891"), ",.2f"), format(D("0.5"), ".0%"), format(D("12"), ">8"), D(1).compare_total(D("1.0")), D("1.5").fma(2, 3), D(7).logical_and if False else "", module.getcontext().rounding)
    for call in (lambda: D(1) / D(0), lambda: D("x"), lambda: D("NaN") < 1, lambda: D(-1).sqrt()):
        try:
            print(call())
        except ArithmeticError as error:
            print(type(error).__name__, [getattr(a, "__name__", a) for a in (error.args[0] if isinstance(error.args[0], list) else error.args)])
