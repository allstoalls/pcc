"""Recursive calls with annotated integers: ``fib(35)``, about 30 million calls."""


def fib(n: int) -> int:
    if n < 2:
        return n
    return fib(n - 1) + fib(n - 2)


print(fib(35))
