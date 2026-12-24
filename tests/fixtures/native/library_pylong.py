# _pylong, the subquadratic conversions in Python.
import _pylong, sys
sys.set_int_max_str_digits(0)
big = 3 ** 20000
text = _pylong.int_to_decimal_string(big); print(len(text), text[:20], text[-20:], text == str(big))
print(_pylong.int_from_string(text) == big, _pylong.int_from_string("12_345 "), _pylong.int_divmod(big, 7 ** 5000) == divmod(big, 7 ** 5000))
print(_pylong.int_to_decimal(-5 ** 3000) == -5 ** 3000, _pylong.int_divmod(-big, 10 ** 40)[1] == -big % 10 ** 40)
