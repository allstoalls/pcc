# One kernel for large integers

Status 2026-12-24: a design. Only the measurements below exist.

pcc has two implementations of large integers. Python's is in
`pcc/runtime/py/py_int*.py`: an array of 32-bit digits, multiplied digit by digit and
divided by Knuth's algorithm D. It copies both operands before each operation.
Haskell's is a list of digits to the base 10^9 in its library, and is the reason
why `primetest` of `nofib` takes more than 40 seconds. Scheme and Prolog stop at 63
bits, and TypeScript refuses `bigint`.

## What others do

All of them keep a small number in one word and a large one in one block of
memory.

| Implementation | Digit | Arithmetic |
| --- | --- | --- |
| GHC (`GHC.Internal.Bignum`) | 64 bits in a `ByteArray#`, the sign in the constructor | GMP, or its own version in Haskell |
| Chez Scheme (`c/number.c`) | 32 bits | Its own, in C: digit by digit, and algorithm D |
| Scryer Prolog | The Rust crate `dashu` | The crate |

pcc builds what it needs itself, so it uses neither GMP nor a crate.

## The design

**The kernel** works on magnitudes: a pointer to 64-bit digits, the lowest first,
and their number. It allocates nothing, knows no signs and reports no errors. The
caller supplies room for the result. The kernel is one pcc-Python module without
runtime dependencies (`__pcc_freestanding__`), so Python's runtime and the
[functional layer](functional-layer.md) link the same object.

It has comparison, addition, subtraction, multiplication, division with
remainder, shifts, the bit operations, and conversion from and to decimal text.

**A language** adds what differs:

| | Division rounds | Division by zero |
| --- | --- | --- |
| Python `//` `%` | down | `ZeroDivisionError` |
| Haskell | `quot` toward zero, `div` down | `DivideByZero` |
| Scheme | `quotient` toward zero, `modulo` down | a condition |
| Prolog | `//` toward zero, `div` down | `evaluation_error` |
| JavaScript `BigInt` | toward zero | `RangeError` |

Bit operations agree everywhere: a negative number acts as if its sign had
infinitely many bits.

**An integer of the functional layer** is a word when it fits in 63 bits. Otherwise
it is an object with its sign in a fixed word and its digits as elements. The
highest digit is never zero, and a number that fits in a word is never an object.
So equal numbers have equal forms.

**Python's objects** keep their layout at first. Two 32-bit digits are one 64-bit
digit in the memory of a little-endian machine, so the kernel can work on them
when their number is even.

## Order of work

1. The backends use the machine's instruction for the high half of a product
   (`umulh`, `mul`) when both factors of an `i128` product are zero-extended words.
   Today such a product becomes four smaller ones. C and Rust gain too.
2. The kernel, tested against CPython's integers with random and extreme operands.
3. The functional layer and Haskell. Then Scheme, Prolog and `bigint`.
4. Python, after a measurement shows that no size of number becomes slower. Its
   operations then work on their operands without copying them.
5. Faster algorithms for long numbers: Karatsuba's multiplication, division by
   halves and conversion of text by halves. Measurements set the lengths from which
   they are used.

## Measurements

One million times `x * x mod m` with numbers of 384 bits, Apple M2 Max, user time:

| | Time | Instructions |
| --- | --- | --- |
| 64-bit digits in C, compiled by pcc | 0.73 s | 10.5 G |
| The same source, compiled by `cc -O1` | 0.18 s | 1.6 G |
| CPython 3.15 | 0.95 s | |

`primetest` needs about 2.4 million such steps with numbers of 63 to 607 bits.
