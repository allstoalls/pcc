"""secrets and random.SystemRandom: sizes, ranges and errors, never the random values."""
import random
import secrets


def error_of(call):
    try:
        call()
    except (ValueError, IndexError, NotImplementedError) as error:
        return type(error).__name__, str(error)
    return "no error"


print(sorted(secrets.__all__))
print(all(0 <= secrets.randbits(5) < 32 for _ in range(200)), secrets.randbits(0), secrets.randbits(200).bit_length() > 100)
print(len({secrets.randbits(128) for _ in range(50)}), {secrets.randbelow(3) for _ in range(300)})
print(len(secrets.token_bytes()), len(secrets.token_bytes(5)), type(secrets.token_bytes(1)).__name__)
print(len(secrets.token_hex()), len(secrets.token_hex(7)), set(secrets.token_hex(500)) == set("0123456789abcdef"))
print(len(secrets.token_urlsafe(16)), "=" in secrets.token_urlsafe(17))
print({secrets.choice("ab") for _ in range(200)} == {"a", "b"}, secrets.compare_digest(b"x", b"x"), secrets.compare_digest("x", "y"))
print(error_of(lambda: secrets.randbelow(0)))
print(error_of(lambda: secrets.randbits(-1)))
print(error_of(lambda: secrets.choice([])))

source = random.SystemRandom()
print(isinstance(source, random.Random), source.seed(5), len(source.randbytes(9)))
print(all(0.0 <= source.random() < 1.0 for _ in range(200)))
print({source.randrange(4) for _ in range(300)}, {source.randrange(10, 0, -5) for _ in range(200)}, {source.randint(1, 2) for _ in range(200)})
print(error_of(source.getstate))
print(error_of(lambda: source.randrange(3, 3)))
print(error_of(lambda: source.randrange(3, 0, 2)))
