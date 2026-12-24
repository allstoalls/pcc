"""CPython's ``_random``: the Mersenne Twister MT19937 behind ``random``.

The generator, its seeding and the order in which it spends its words follow
Modules/_randommodule.c, so a seed gives the same numbers as with CPython.
"""

import operator
import os

_N = 624
_M = 397
_WORD = 0xFFFFFFFF


def _mix(high: int, low: int, far: int) -> int:
    """One word of the next state from two neighbours and the word M ahead."""
    joined: int = (high & 0x80000000) | (low & 0x7FFFFFFF)
    word: int = far ^ (joined >> 1)
    if joined & 1:
        word ^= 0x9908B0DF
    return word


class Random:
    """Random() -> create a random number generator with its own internal state."""

    def __init__(self, x=None):
        self.seed(x)

    def seed(self, n=None):
        """Seed from an int, from the hash of another object, or with None
        from the operating system."""
        if n is None:
            self._seed_words([int.from_bytes(os.urandom(4), "little") for _ in range(_N)])
            return
        if type(n) is int:
            value = abs(n)
        elif isinstance(n, int):
            value = abs(int(n))
        else:
            value = hash(n) & 0xFFFFFFFFFFFFFFFF
        words = []
        while value:
            words.append(value & _WORD)
            value >>= 32
        self._seed_words(words or [0])

    def _seed_words(self, key):
        state = [0] * _N
        previous: int = 19650218
        state[0] = previous
        i: int = 1
        while i < _N:
            previous = (1812433253 * (previous ^ (previous >> 30)) + i) & _WORD
            state[i] = previous
            i += 1
        previous = state[0]
        count: int = len(key)
        i = 1
        j: int = 0
        left: int = _N if _N > count else count
        while left:
            previous = ((state[i] ^ ((previous ^ (previous >> 30)) * 1664525)) + key[j] + j) & _WORD
            state[i] = previous
            i += 1
            j += 1
            if i >= _N:
                state[0] = previous
                i = 1
            if j >= count:
                j = 0
            left -= 1
        left = _N - 1
        while left:
            previous = ((state[i] ^ ((previous ^ (previous >> 30)) * 1566083941)) - i) & _WORD
            state[i] = previous
            i += 1
            if i >= _N:
                state[0] = previous
                i = 1
            left -= 1
        state[0] = 0x80000000
        self._state = state
        self._index = _N

    def _refill(self):
        state = self._state
        k: int = 0
        while k < _N - _M:
            state[k] = _mix(state[k], state[k + 1], state[k + _M])
            k += 1
        while k < _N - 1:
            state[k] = _mix(state[k], state[k + 1], state[k + _M - _N])
            k += 1
        state[_N - 1] = _mix(state[_N - 1], state[0], state[_M - 1])
        self._index = 0

    def _word(self) -> int:
        if self._index >= _N:
            self._refill()
        y: int = self._state[self._index]
        self._index += 1
        y ^= y >> 11
        y ^= (y << 7) & 0x9D2C5680
        y ^= (y << 15) & 0xEFC60000
        return y ^ (y >> 18)

    def random(self):
        """random() -> x in the interval [0, 1)."""
        high: int = self._word() >> 5
        low: int = self._word() >> 6
        return (high * 67108864.0 + low) * (1.0 / 9007199254740992.0)

    def getrandbits(self, k, /):
        """getrandbits(k) -> x.  Generates an int with k random bits."""
        bits: int = operator.index(k)
        if bits < 0:
            raise ValueError("Cannot convert negative int")
        if bits == 0:
            return 0
        if bits <= 32:
            return self._word() >> (32 - bits)
        size: int = (bits + 31) // 32 * 4
        data = bytearray(size)
        for start in range(0, size, 4):
            word: int = self._word()
            if bits < 32:
                word >>= 32 - bits
            bits -= 32
            data[start] = word & 255
            data[start + 1] = word >> 8 & 255
            data[start + 2] = word >> 16 & 255
            data[start + 3] = word >> 24
        return int.from_bytes(data, "little")

    def getstate(self):
        """getstate() -> tuple containing the current state."""
        return tuple(self._state) + (self._index,)

    def setstate(self, state, /):
        """setstate(state) -> None.  Restores generator state."""
        if not isinstance(state, tuple):
            raise TypeError("state vector must be a tuple")
        if len(state) != _N + 1:
            raise ValueError("state vector is the wrong size")
        words = [operator.index(word) & _WORD for word in state[:_N]]
        index: int = operator.index(state[_N])
        if index < 0 or index > _N:
            raise ValueError("invalid state")
        self._state = words
        self._index = index
