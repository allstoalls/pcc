from __future__ import annotations

"""The functions that a module with 128-bit integers gets for operations no target has.

compiler-rt has ``__floattidf``, ``__fixdfti``, ``__muloti4`` and their
relatives for these. A pcc program has no compiler-rt, so
self_backend_wide_int.py adds the text below to the module that needs it and
then splits its ``i128`` values as it does those of the program.
"""


def to_float_ir(name: str, dtype: str) -> str:
    """The nearest ``dtype`` of a signed or an unsigned value, ties to even.

    The top 64 bits of the normalized magnitude keep in their lowest bit
    whether a lower one is set. One conversion then rounds them, because no
    result has more than 62 bits, and the scale is a power of two. The format
    with 64 bits holds both words exactly, so that only the sum rounds.
    """
    head = "define internal " + dtype + " @" + name + """(i128 %value, i64 %signed) {
entry:
  %below = icmp slt i128 %value, 0
  %wanted = icmp ne i64 %signed, 0
  %negative = and i1 %below, %wanted
  %minus = sub i128 0, %value
  %size = select i1 %negative, i128 %minus, i128 %value
  %shifted = lshr i128 %size, 64
  %high = trunc i128 %shifted to i64
  %low = trunc i128 %size to i64
"""
    if dtype == "x86_fp80":
        body = """  %first = uitofp i64 %high to T
  %word = uitofp i64 4294967296 to T
  %first32 = fmul T %first, %word
  %first64 = fmul T %first32, %word
  %second = uitofp i64 %low to T
  %result = fadd T %first64, %second
  br i1 %negative, label %under, label %over
"""
    else:
        body = """  %narrow = icmp eq i64 %high, 0
  br i1 %narrow, label %one, label %two
one:
  %single = uitofp i64 %low to T
  br label %done
two:
  %zeros = call i64 @llvm.ctlz.i64(i64 %high, i1 false)
  %count = zext i64 %zeros to i128
  %normal = shl i128 %size, %count
  %normal64 = lshr i128 %normal, 64
  %top = trunc i128 %normal64 to i64
  %rest = trunc i128 %normal to i64
  %inexact = icmp ne i64 %rest, 0
  %sticky = zext i1 %inexact to i64
  %kept = or i64 %top, %sticky
  %rounded = uitofp i64 %kept to T
  %places = sub i64 63, %zeros
  %power = shl i64 1, %places
  %scale = uitofp i64 %power to T
  %half = fmul T %rounded, %scale
  %double = fadd T %half, %half
  br label %done
done:
  %result = phi T [ %single, %one ], [ %double, %two ]
  br i1 %negative, label %under, label %over
"""
    tail = """under:
  %opposite = fneg T %result
  ret T %opposite
over:
  ret T %result
}"""
    return head + (body + tail).replace(" T ", " " + dtype + " ").replace(" to T\n", " to " + dtype + "\n")


def from_float_ir(name: str, dtype: str) -> str:
    """The integral part. A value that the integer type cannot hold has no defined result.

    Both quotients and the difference are exact, because each factor is a
    power of two and the high word has no more digits than the operand.
    """
    return ("define internal i128 @" + name + """(T %value, i64 %signed) {
entry:
  %zero = uitofp i64 0 to T
  %below = fcmp olt T %value, %zero
  %wanted = icmp ne i64 %signed, 0
  %negative = and i1 %below, %wanted
  %word = uitofp i64 4294967296 to T
  br i1 %negative, label %under, label %over
under:
  %opposite = fneg T %value
  br label %split
over:
  br label %split
split:
  %size = phi T [ %opposite, %under ], [ %value, %over ]
  %down32 = fdiv T %size, %word
  %down64 = fdiv T %down32, %word
  %high = fptoui T %down64 to i64
  %first = uitofp i64 %high to T
  %up32 = fmul T %first, %word
  %up64 = fmul T %up32, %word
  %rest = fsub T %size, %up64
  %low = fptoui T %rest to i64
  %high128 = zext i64 %high to i128
  %upper = shl i128 %high128, 64
  %lower = zext i64 %low to i128
  %result = or i128 %upper, %lower
  %minus = sub i128 0, %result
  %signed_result = select i1 %negative, i128 %minus, i128 %result
  ret i128 %signed_result
}""").replace("(T ", "(" + dtype + " ").replace(" T ", " " + dtype + " ").replace(" to T\n", " to " + dtype + "\n")


def multiply_overflow_ir(name: str) -> str:
    """Whether the product of two signed or two unsigned values needs more than 128 bits."""
    return "define internal i64 @" + name + """(i128 %a, i128 %b, i64 %signed) {
entry:
  %wanted = icmp ne i64 %signed, 0
  %abelow = icmp slt i128 %a, 0
  %bbelow = icmp slt i128 %b, 0
  %aneg = and i1 %abelow, %wanted
  %bneg = and i1 %bbelow, %wanted
  %aminus = sub i128 0, %a
  %bminus = sub i128 0, %b
  %x = select i1 %aneg, i128 %aminus, i128 %a
  %y = select i1 %bneg, i128 %bminus, i128 %b
  %xl = and i128 %x, 18446744073709551615
  %yl = and i128 %y, 18446744073709551615
  %xh = lshr i128 %x, 64
  %yh = lshr i128 %y, 64
  %xwide = icmp ne i128 %xh, 0
  %ywide = icmp ne i128 %yh, 0
  %both = and i1 %xwide, %ywide
  %low = mul i128 %xl, %yl
  %first = mul i128 %xh, %yl
  %second = mul i128 %yh, %xl
  %crossed = add i128 %first, %second
  %carry = lshr i128 %low, 64
  %middle = add i128 %crossed, %carry
  %above = lshr i128 %middle, 64
  %large = icmp ne i128 %above, 0
  %unsigned = or i1 %both, %large
  %size = mul i128 %x, %y
  %opposite = xor i1 %aneg, %bneg
  %slack = zext i1 %opposite to i128
  %limit = add i128 170141183460469231731687303715884105727, %slack
  %beyond = icmp ugt i128 %size, %limit
  %range = and i1 %beyond, %wanted
  %any = or i1 %unsigned, %range
  %result = zext i1 %any to i64
  ret i64 %result
}"""
