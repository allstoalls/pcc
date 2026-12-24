# One kernel for large integers

Status 2026-12-24: the kernel exists and is tested
([`freestanding_natural.py`](../../pcc/runtime/py/freestanding_natural.py)). No
language uses it yet, and the runtime's archive does not contain it.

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
[functional layer](functional-layer.md) can link the same object of 7 KB.

It has comparison, addition, subtraction, multiplication, division with
remainder, shifts, the bit operations, and conversion from and to text in the
bases 2 to 36. Each function says how much room it needs and which operands the
result may overwrite. Three things make it fast:

- **The high product.** `unsigned_mul_high_i64` of `pcc.unsafe` is one instruction.
- **Carries as numbers.** A carry is not predictable, so a branch on it costs more
  than the rest of the step. `unsigned_less_i64` gives a comparison as 0 or 1, for
  which arm64 needs two instructions.
- **Division by multiplication.** The machine has no fast division of two digits by
  one. Each division computes a reciprocal once and then multiplies by it.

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

1. Done: the backends have an operation for the high half of a product
   (`umulh`, `mul`). The 128-bit integers of C and Rust use it too.
2. Done: the kernel, tested against CPython's integers with random and extreme
   operands on arm64 macOS and x86-64 Linux.
3. The functional layer and Haskell. Then Scheme, Prolog and `bigint`.
4. Python, after a measurement shows that no size of number becomes slower. Its
   operations then work on their operands without copying them.
5. Faster algorithms for long numbers: Karatsuba's multiplication, division by
   halves and conversion of text by halves. Text in a base that is a power of two
   needs only shifts. Measurements set the lengths from which they are used.

## Measurements

Apple M2 Max, 2026-12-24, processor time of one operation in nanoseconds, the best
of three. CPython 3.15.3 also makes the object of the result and interprets the
expression, about 25 ns together, so the short numbers say little about it. The
machine did other work at the same time.

| 64-bit digits | | Add | Multiply | Square | Divide twice the length | To text | From text |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | kernel | 2 | 3 | 4 | 19 | 34 | 15 |
| | CPython | 24 | 41 | 37 | 82 | 47 | 46 |
| 6 | kernel | 5 | 42 | 32 | 133 | 186 | 142 |
| | CPython | 30 | 213 | 148 | 648 | 196 | 237 |
| 16 | kernel | 11 | 268 | 189 | 541 | 841 | 431 |
| | CPython | 45 | 1771 | 830 | 3105 | 1232 | 1061 |
| 64 | kernel | 62 | 5080 | 2643 | 5296 | 11559 | 4020 |
| | CPython | 175 | 19293 | 14142 | 40478 | 18765 | 12932 |
| 256 | kernel | 323 | 93225 | 44802 | 75469 | 183634 | 63673 |
| | CPython | 600 | 180733 | 135667 | 403033 | 342900 | 201733 |

CPython multiplies numbers of more than about 32 of these digits by Karatsuba's
algorithm, so it comes closer as they grow.

`x * x mod m` with numbers of 384 bits, the step that `primetest` needs about 2.4
million times:

| | Time |
| --- | --- |
| The kernel | 0.19 µs |
| 64-bit digits in C, compiled by `cc -O1` | 0.18 µs |
| The same C, compiled by pcc before it had the high product | 0.73 µs |
| CPython 3.15.3 | 0.87 µs |
