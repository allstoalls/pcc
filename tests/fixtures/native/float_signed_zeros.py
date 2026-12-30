# Results that underflow to a zero keep their sign, and a power of two halfway
# below the smallest float rounds to zero.
import math
def pw(a, b): return a ** b
def fm(a, b): return math.fmod(a, b)
def mo(a, b): return a % b
print(pw(-1e-200, 3), pw(-1e-200, 3.0), math.pow(-1e-200, 3), pw(-2.0, -1075), pw(-2.0, -1074), pw(-0.0, 3), pw(-5e-324, 1))
print(fm(-4.0, 2.0), fm(-6.5, 0.5), fm(4.0, -2.0), mo(-4.0, 2.0), mo(4.0, -2.0), fm(-0.0, 1.0))
print(float("-1e-400"), float("-0"), float("-0x1p-1076".replace("0x1p-1076", "0.0")), float.fromhex("-0x1p-1076"), float.fromhex("-0x1p-1074"))
for f in (math.sin, math.tan, math.asin, math.atan, math.sinh, math.tanh, math.asinh, math.atanh, math.expm1, math.log1p, math.cbrt, math.erf, math.sqrt, math.fabs, math.ceil, math.floor, math.trunc):
    # The last digit of a cube root depends on the C library.
    print(f.__name__, *(f(x) if f is not math.cbrt else "%.14g" % f(x) for x in (-0.0, -5e-324, -1e-310, -1e-20) if not (f is math.sqrt and x < 0)))
print(math.ldexp(-1.0, -1080), math.ldexp(-1.0, -1075), math.ldexp(-1.0, -1074), math.remainder(-4.0, 2.0), math.remainder(-3.0, 2.0), math.copysign(0.0, -1.0), math.modf(-3.0), math.modf(-0.0), math.frexp(-0.0), math.nextafter(-5e-324, 0.0))
print(round(-0.4), round(-0.4, 0), round(-0.004, 2), -0.0 + 0.0, -0.0 - 0.0, -1e-200 * 1e-200, math.fsum([-0.0]), math.prod([-0.0, 1.0]), sum([-0.0]), math.hypot(-0.0), math.exp2(-1080), math.lgamma(1.0))
print(pw(-1e-200, 3), pw(-1e-200, 3.0), math.pow(-1e-200, 3.0), pw(1e-200, 3), pw(-1e-200, 5))
print(pw(-2.0, -1075), pw(2.0, -1075), pw(2.0, -1075.0), math.pow(2.0, -1075), pw(3.0, -678), pw(-2.0, -1076), pw(2.0, -1074), pw(1.5, -1840))
print(pw(-1e200, -3), pw(-1e200, -2), pw(-1e-162, 2), pw(-1e-110, 3))
print(-1 / 10 ** 400, 1 / -10 ** 400, 0 / -5, -1 / 2 ** 1074, -1 / 2 ** 1075, -3 / 2 ** 1075, 1 / 10 ** 400, -(10 ** 30) / 10 ** 360)
print(complex(-0.0, 0.0) * -1, -(0j), divmod(-0.0, 1.0), divmod(-1e-320, 1.0), -7.0 // 2.0, -0.0 // 3.0, 0.0 // -3.0, -4.0 % 2.0, 4.0 % -2.0)
print(sum([-0.0, -0.0]), max(-0.0, 0.0), min(0.0, -0.0), abs(-0.0), round(-0.0), round(-0.25, 1), round(-2.5), float(-0), int(-0.0), -0.0 == 0.0, hash(-0.0))
print("%g %e %.0f %s" % (-0.0, -0.0, -0.4, -0.0), format(-0.001, ".1f"), format(-0.001, "z.1f"), f"{-0.0:+}", repr(-0.0), str(complex(-0.0, -0.0)))
