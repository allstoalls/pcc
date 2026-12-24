"""An integer argument takes the number of an int subclass: neither
__index__ nor __int__ of the subclass runs. int() does run __int__."""
import operator, os


class Number(int):
    def __index__(self):
        print("__index__")
        return 99

    def __int__(self):
        print("__int__")
        return 98


five = Number(5)
letters = [1, 2, 3, 4, 5, 6, 7]
print(operator.index(five), type(operator.index(five)), operator.index(Number(2 ** 70)))
print([0] * five, letters[five], letters[:five], letters[five:], (0, 1, 2, 3, 4, 5)[five], "abcdefg"[five], b"abcdefg"[five])
print(hex(five), bin(five), oct(five), chr(five) == "\x05", range(five), bytes(five), "%x" % five, "%d" % five)
print((3).to_bytes(five), round(2.123456789, five), 1 << five, "ab".center(five), divmod(five, 3), pow(2, five))
del letters[five]
print(letters, isinstance(os.dup(Number(1)), int), os.isatty(Number(0)) in (True, False))
print(int(five))
