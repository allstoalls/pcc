"""bytes operations that work on whole words, against CPython.

Every length around the words and blocks of the loops, every place in them,
and well-formed and malformed UTF-8 under each error handler.
"""
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

PROGRAM = r'''
def note(kind, value, seen):
    seen[kind] = (seen.get(kind, 7) * 1000003 + hash_of(value)) % 2305843009213693951


def hash_of(value):
    if isinstance(value, (list, tuple)):
        total = 17
        for item in value:
            total = (total * 31 + hash_of(item)) % 1000000007
        return total
    if isinstance(value, bool):
        return 3 if value else 5
    if isinstance(value, int):
        return value % 1000000007
    total = 11 if isinstance(value, str) else 13 if isinstance(value, bytes) else 19
    if isinstance(value, str):
        for letter in value:
            total = (total * 257 + ord(letter)) % 1000000007
        return (total + len(value)) % 1000000007
    for byte in value:
        total = (total * 257 + byte) % 1000000007
    return total


def attempt(call):
    try:
        return call()
    except UnicodeDecodeError as error:
        return (error.encoding, error.start, error.end, error.reason)
    except (ValueError, TypeError) as error:
        return str(error)


class Digits:
    def __init__(self, seed):
        self.seed = seed

    def below(self, limit):
        self.seed = (self.seed * 1103515245 + 12345) % 2147483648
        return (self.seed >> 8) % limit


def searches(seen):
    digits = Digits(5)
    for length in list(range(0, 42)) + [63, 64, 65, 127, 300, 2047, 2048, 2060]:
        text = bytes([97 + digits.below(3) for _ in range(length)])
        for part in (b"", b"a", b"b", b"z", b"ab", b"aba", b"cabcabca", text[-3:], text[:5]):
            note("find", (text.find(part), text.rfind(part), text.count(part), part in text), seen)
            for start, end in ((1, length), (0, -1), (3, 17), (length, length), (length + 1, None), (-5, None)):
                note("range", (text.find(part, start, end), text.rfind(part, start, end),
                               text.count(part, start, end)), seen)
            if part:
                note("split", (text.split(part), text.split(part, 1), text.rsplit(part, 2),
                               text.partition(part), text.rpartition(part)), seen)
            for new in (b"", b"q", b"xyz"):
                note("replace", (text.replace(part, new), text.replace(part, new, 2),
                                 text.replace(part, new, 0), bytearray(text).replace(part, new)), seen)
        for byte in (97, 98, 122, 0, 255):
            note("byte", (text.find(byte), text.rfind(byte), text.count(byte), byte in text), seen)
    ends = bytes(range(256)) * 9
    for byte in range(256):
        note("every", (ends.find(byte), ends.rfind(byte), ends.count(byte), ends.count(byte, 1, -1)), seen)
    for length in range(0, 70):
        for at in range(length):
            row = b"\x01" * at + b"\x00" + b"\x01" * (length - at - 1)
            note("place", (row.find(b"\x00"), row.rfind(b"\x00"), row.count(b"\x00"), row.count(1),
                           row.rfind(0), row.find(b"\x00\x01")), seen)


def orders(seen):
    for length in range(0, 70):
        one = bytes([(i * 7 + 200) % 256 for i in range(length)])
        note("same", (one == bytes(one), one < one, one <= one, one == one[:-1], one[:-1] < one), seen)
        for at in range(length):
            other = one[:at] + bytes([(one[at] + 128) % 256]) + one[at + 1:]
            note("order", (one == other, one != other, one < other, one > other, one <= other, one >= other,
                           bytearray(one) == other, one > bytearray(other), one[:at] == other[:at]), seen)


def pieces(seen):
    for length in (0, 1, 2, 7, 8, 9, 40):
        row = bytes(range(length))
        for step in (1, 2, 3, 7, 8, 9, 40, 41, 10 ** 12, 2 ** 62, -1, -2, -3, -8, -9, -41, -(10 ** 12), -(2 ** 62)):
            for lo in (None, 0, 1, 3, length - 1, length, length + 5, -1, -3, -length, -length - 4):
                for hi in (None, 0, 2, length - 1, length, length + 5, -1, -4, -length - 1):
                    note("slice", (row[lo:hi:step], bytearray(row)[lo:hi:step]), seen)
    for count in (-1, 0, 1, 2, 3, 7, 8, 100, 1001):
        for part in (b"", b"a", b"ab", b"abc", bytes(range(9)), bytes(range(200))):
            note("repeat", (part * count, count * bytearray(part)), seen)
        for part in ("", "a", "ab", "\u00e9", "a\u4e2d", "\U0001f600bc"):
            text = part * count
            note("repeat", (text, len(text), text[-2:]), seen)


def texts(seen):
    names = ("strict", "ignore", "replace", "surrogateescape", "backslashreplace")
    tails = [b"", b"\x80", b"\xc2", b"\xc3\xa9", b"\xe4\xb8\xad", b"\xf0\x9f\x98\x80", b"\xc0\x80", b"\xe0\x9f\xbf",
             b"\xe0\xa0\x80", b"\xed\x9f\xbf", b"\xed\xa0\x80", b"\xee\x80\x80", b"\xf0\x8f\xbf\xbf",
             b"\xf0\x90\x80\x80", b"\xf4\x8f\xbf\xbf", b"\xf4\x90\x80\x80", b"\xf5\x80\x80\x80", b"\xff",
             b"\xe4\xb8", b"\xf0\x9f\x98", b"\xe4\xb8a", b"\xf0\x9fab", b"\xc3a"]
    for length in (0, 1, 7, 8, 9, 31, 32, 33, 40, 100):
        plain = bytes([33 + i % 90 for i in range(length)])
        for tail in tails:
            for raw in (plain + tail, tail + plain, plain + tail + plain, plain + tail + b"\xc3\xa9" + tail):
                for name in names:
                    for codec in ("utf-8", "ascii", "latin-1", "utf-8-sig"):
                        text = attempt(lambda: raw.decode(codec, name))
                        note("decode", (text, len(text)), seen)
                note("decode", attempt(lambda: str(bytearray(raw), "utf-8")), seen)
        text = plain.decode()
        note("encode", (text.encode(), text.encode("ascii"), text.encode("latin-1"), text.isascii(),
                        (text + "\u00e9").isascii(), (text + "\u00e9" + text).encode()), seen)
    for first in range(128, 256):
        for second in (0, 65, 127, 128, 143, 144, 159, 160, 191, 192, 255):
            for rest in (b"", b"\x80", b"\x80\x80", b"\xbf\xbf\xbf", b"a"):
                raw = b"12345678" + bytes([first, second]) + rest
                note("pairs", (attempt(lambda: raw.decode()), raw.decode("utf-8", "replace"),
                               attempt(lambda: raw.decode("utf-8", "surrogatepass"))), seen)


class Seven:
    def __index__(self):
        return 7


def conversions(seen):
    for length in range(0, 30):
        row = bytes([(i * 37 + 9) % 256 for i in range(length)])
        note("hex", (row.hex(), bytearray(row).hex(), row.hex(":"), row.hex("-", 3), row.hex("-", -4),
                     bytes.fromhex(row.hex()), len(row.hex())), seen)
        note("list", (bytes(list(row)), bytearray(tuple(row)), bytes(tuple(row))), seen)
    note("hex", bytes(range(256)).hex(), seen)
    for items in ([1, True, 2], [1, Seven(), 255], [1, 256, 2], [3, -1], [3, 2 ** 70], [1, "a"], (0, None), [1.0]):
        note("list", (attempt(lambda: bytes(items)), attempt(lambda: bytearray(items))), seen)
    table = bytes(range(255, -1, -1))
    row = bytes(range(256)) * 2
    note("translate", (row.translate(table), row.translate(table, b"abc"), row.translate(None, b"xyz"),
                       row.translate(None), bytearray(row).translate(table), b"".translate(table)), seen)


class Backwards(bytes):
    def __iter__(self):
        return iter([3, 2, 1])


def items(seen):
    for length in list(range(0, 20)) + [255, 256, 257, 511, 512, 513, 1500]:
        row = bytes([(i * 91 + 7) % 256 for i in range(length)])
        few = bytes([i * i % 7 for i in range(length)])
        for data in (row, few):
            grown = [-1]
            grown.extend(data)
            grown += data
            note("items", (list(data), tuple(data), grown, [*data, *data], sorted(set(data)),
                           len(frozenset(data)), list(set(data)) == list(set(list(data)))), seen)
            note("sums", (sum(data), sum(data, 5), sum(data, 2 ** 62 - 3), sum(data, 2 ** 80), sum(data, True),
                          int(sum(data, 0.5) * 2), sum(bytearray(data)), sum(iter(data[1:]), -4)), seen)
            if data:
                note("extremes", (max(data), min(data), max(bytearray(data)), max(data, key=lambda b: -b)), seen)
        steps = iter(row)
        next(steps, None)
        note("sums", (sum(steps), sum(steps), list(steps)), seen)
        steps = iter(row)
        next(steps, None)
        note("items", (list(steps), list(steps)), seen)
    own = Backwards(b"abc")
    note("items", (list(own), tuple(own), sorted(set(own)), sum(own), max(own)), seen)
    note("extremes", (attempt(lambda: max(b"")), attempt(lambda: min(b"")), sum(b""), list(b""), list(set(b""))), seen)


def digits_of(seen):
    good = b"0123456789abcdefABCDEF"
    for length in range(0, 36):
        text = bytes([good[(i * 5 + length) % 22] for i in range(length)])
        note("fromhex", (attempt(lambda: bytes.fromhex(text.decode())), attempt(lambda: bytearray.fromhex(text.decode()))), seen)
        spaced = text[:2] + b" " + text[2:12] + b"\t\n" + text[12:]
        note("fromhex", attempt(lambda: bytes.fromhex(spaced.decode())), seen)
    for place in range(17):
        for other in range(256):
            text = b"0a1B2c3D4e5F6789ab"
            text = text[:place] + bytes([other]) + text[place + 1:]
            note("fromhex", attempt(lambda: bytes.fromhex(text.decode("latin-1"))), seen)


def main():
    seen = {}
    items(seen)
    digits_of(seen)
    searches(seen)
    orders(seen)
    pieces(seen)
    texts(seen)
    conversions(seen)
    for kind in sorted(seen):
        print(kind, seen[kind])


main()
'''


@pytest.mark.integration
def test_bytes_operations_match_cpython(tmp_path, pcc_runtime_archive):
    source = tmp_path / "bytes_words.py"
    source.write_text(PROGRAM)
    binary = tmp_path / "bytes_words"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=120)
    assert expected.returncode == 0, expected.stderr
    got = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120)
    assert (got.returncode, got.stdout.splitlines(), got.stderr) == (0, expected.stdout.splitlines(), "")
