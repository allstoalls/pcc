"""Powers modulo odd numbers against CPython's pow."""
import ctypes
import random

from tests.python.freestanding_library import NATIVE, library, word

pytestmark = NATIVE


def test_modular_powers(tmp_path):
    power = word(library("freestanding_modular_power", tmp_path), "pcc_modular_power")

    def run(base, exponent, modulus, size):
        out = ctypes.create_string_buffer(size)
        data = exponent.to_bytes((exponent.bit_length() + 7) // 8, "big")
        result = power(out, base.to_bytes(size, "big"), data, len(data), modulus.to_bytes(size, "big"), size)
        return int.from_bytes(out.raw, "big") if result == 0 else result
    chance = random.Random(7)
    for bits in (2, 3, 8, 31, 32, 33, 63, 64, 65, 127, 128, 255, 256, 511, 521, 1023, 1024):
        for _ in range(12):
            modulus = chance.getrandbits(bits) | 1 | 1 << bits - 1
            size = (bits + 7) // 8 + chance.randrange(3)
            base = chance.randrange(modulus)
            exponent = chance.getrandbits(chance.randrange(1, bits + 9))
            assert run(base, exponent, modulus, size) == pow(base, exponent, modulus), (base, exponent, modulus)
    full = (1 << 256) - 1  # Every limb is full.
    for modulus in (full, full - 2, (1 << 255) + 1, (1 << 224) + 1):
        for base in (0, 1, 2, modulus - 1, modulus - 2):
            for exponent in (0, 1, 2, 3, 65537, modulus - 1):
                assert run(base, exponent, modulus, 32) == pow(base, exponent, modulus)
    for bits in (2048, 3072, 4096, 16384):
        modulus = chance.getrandbits(bits) | 1 | 1 << bits - 1
        base = chance.randrange(modulus)
        assert run(base, 65537, modulus, bits // 8) == pow(base, 65537, modulus)
    assert run(3, 5, 10, 1) == -1  # An even modulus.
    assert run(0, 5, 1, 4) == -1
    assert run(7, 5, 7, 4) == -1  # The base is not below the modulus.
    assert run(1, 1, 3, 2052) == -1
