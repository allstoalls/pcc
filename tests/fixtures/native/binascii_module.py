"""binascii's base64 and CRC-32: sizes, alphabets, lines, and what each rule refuses."""
import binascii
import random

chance = random.Random(11)
sizes = [*range(20), 57, 58, 255, 1000, 4097, 196607, 196608, 196609, 400000]
blocks = [chance.randbytes(size) for size in sizes]


def shown(function, *arguments, **options):
    """A short form of the result, or the exception."""
    try:
        value = function(*arguments, **options)
    except Exception as error:
        return type(error).__name__ + ": " + str(error)
    if type(value) is bytes and len(value) > 40:
        return type(value).__name__, len(value), value[:12], value[-12:], hash_of(value)
    return type(value).__name__, value


def hash_of(data):
    total = 0
    for value in data:
        total = (total * 31 + value) % 1000003
    return total


for data in blocks:
    text = binascii.b2a_base64(data)
    print(len(data), shown(binascii.b2a_base64, data), binascii.a2b_base64(text) == data,
          binascii.crc32(data), binascii.crc32(data[5:], binascii.crc32(data[:5])) == binascii.crc32(data))
    for options in ({"newline": False}, {"padded": False}, {"wrapcol": 1}, {"wrapcol": 7, "newline": False},
                    {"wrapcol": 76}, {"wrapcol": 2 ** 64 - 1}, {"wrapcol": 2 ** 63},
                    {"alphabet": binascii.URLSAFE_BASE64_ALPHABET, "padded": False, "wrapcol": 8}):
        text = binascii.b2a_base64(data, **options)
        alphabet = options.get("alphabet", binascii.BASE64_ALPHABET)
        back = binascii.a2b_base64(text, padded=options.get("padded", True), alphabet=alphabet)
        print(" ", sorted(options), shown(binascii.b2a_base64, data, **options), back == data)

# Every kind of buffer, and what is none.
for data in (bytearray(b"some bytes"), memoryview(b"some bytes")[2:], memoryview(b"some bytes")[::2], "text", 5, None):
    print(shown(binascii.b2a_base64, data), shown(binascii.crc32, data), shown(binascii.a2b_base64, data))
for options in ({"alphabet": b"short"}, {"alphabet": "x" * 64}, {"wrapcol": -1}, {"wrapcol": 2 ** 64}, {"wrapcol": 1.5}):
    print(shown(binascii.b2a_base64, b"abc", **options), shown(binascii.a2b_base64, b"YWJj", **options))
for start in (0, 1, -1, 2 ** 32, 2 ** 70 + 3, True, 1.5):
    print(shown(binascii.crc32, b"123456789", start), shown(binascii.crc_hqx, b"123456789", start))
print(shown(binascii.a2b_base64, "YWJj\u00e9"))

# Short texts of digits, padding, lines and other characters under all rules.
rules = [{}, {"strict_mode": True}, {"strict_mode": False}, {"padded": False}, {"canonical": True},
         {"strict_mode": True, "padded": False}, {"strict_mode": True, "canonical": True},
         {"ignorechars": b""}, {"ignorechars": b"\n"}, {"ignorechars": b"=!"}, {"ignorechars": b"\nA", "padded": False},
         {"strict_mode": False, "ignorechars": b"\n"}, {"ignorechars": b"=", "canonical": True}]
texts = ["", "=", "A", "AA", "AAA", "AAAA", "A=", "AA=", "AA==", "AAA=", "AAA==", "AAAA=", "AA==AA==", "AA=A", "AA=A=",
         "=AAA", "AB==", "AAB=", "AA\n==", "AA=\n=", "AA==\n", "\nAAAA", "AAAA====", "AAAAAAAAA", "AAAA!AAAA", "////"]
for _ in range(300):
    texts.append("".join(chance.choices("AZaz09+/=\n!", (8, 8, 8, 8, 8, 8, 4, 4, 5, 2, 1), k=chance.randrange(1, 14))))
for text in texts:
    print(repr(text), [shown(binascii.a2b_base64, text, **options) for options in rules])
