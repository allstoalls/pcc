"""hashlib, hmac, base64, binascii, random seeds and secrets."""
import hashlib
data = [b"", b"abc", b"a" * 63, b"b" * 64, b"c" * 111, b"d" * 112, b"e" * 128, bytes(range(256)) * 5]
for name in ("md5", "sha1", "sha224", "sha256", "sha384", "sha512", "sha3_224", "sha3_256", "sha3_384", "sha3_512", "blake2b", "blake2s"):
    h = hashlib.new(name)
    for d in data:
        print(name, len(d), getattr(hashlib, name)(d).hexdigest()); h.update(d)
    c = h.copy(); c.update(b"more"); print(h.hexdigest(), c.digest()[:4], h.name, h.digest_size, h.block_size)
for f in (hashlib.shake_128, hashlib.shake_256):
    for d in data: print(f(d).hexdigest(10), f(d).digest(200)[-5:])
print(hashlib.sha256(b"x"[:0]).hexdigest() == hashlib.sha256().hexdigest(), sorted(hashlib.algorithms_guaranteed))

import hashlib, _md5, _sha2, _sha3, _blake2, _hashlib
def r(f, *a, **k):
    try: print(f(*a, **k))
    except Exception as e: print(type(e).__name__, e)
r(hashlib.sha256, "x"); r(hashlib.new, "nope"); r(hashlib.new, 3); r(_sha2.sha256, "x"); r(hashlib.md5().update, "x"); r(hashlib.md5, 1)
for k in (dict(digest_size=65), dict(key=b"x" * 65), dict(salt=b"x" * 17), dict(person=b"x" * 17), dict(fanout=256), dict(depth=0), dict(leaf_size=2 ** 32), dict(node_offset=2 ** 64), dict(node_depth=256), dict(inner_size=65)): r(hashlib.blake2b, **k)
print(hashlib.blake2b(b"a", digest_size=5, key=b"k", salt=b"s", person=b"p", fanout=2, depth=2, leaf_size=100, node_offset=3, node_depth=1, inner_size=9, last_node=True).hexdigest(), hashlib.blake2s(b"a", key=b"k").hexdigest(), hashlib.blake2b.MAX_KEY_SIZE)
r(hashlib.shake_128().digest, -1); r(hashlib.pbkdf2_hmac, "sha1", b"", b"", 0); r(hashlib.pbkdf2_hmac, "sha1", b"", b"", 1, 0); r(hashlib.pbkdf2_hmac, "sha1", "", b"", 1); r(hashlib.scrypt, b"", salt=b"", n=3, r=1, p=1)
print(hashlib.pbkdf2_hmac("sha256", b"pw", b"salt", 1000).hex(), hashlib.pbkdf2_hmac("sha512", b"pw", b"salt", 7, 100).hex(), hashlib.pbkdf2_hmac("md5", b"p" * 99, b"salt", 3).hex(), hashlib.pbkdf2_hmac("sha1", b"pw", b"salt", 4096, 25).hex())
print(hashlib.scrypt(b"pw", salt=b"NaCl", n=1024, r=8, p=1).hex())
print(hashlib.sha3_256()._suffix if hasattr(hashlib.sha3_256(), "_suffix") else b"\6", _sha3.sha3_256()._capacity_bits, _sha3.shake_128().name)

import hmac, hashlib
print(hmac.new(b"k", b"m", "sha256").hexdigest(), hmac.digest(b"k", b"m", "sha1"), hmac.compare_digest(b"a", b"b"), hmac.compare_digest("a", "a"))
h = hmac.new(b"k" * 100, digestmod=hashlib.sha256); h.update(b"a"); c = h.copy(); c.update(b"b"); print(h.hexdigest(), c.hexdigest(), h.name, h.digest_size, h.block_size)
for m in ("md5", "sha224", "sha384", "sha512", "sha3_256", "blake2b"): print(m, hmac.new(b"key", b"msg", m).hexdigest())
def r(f, *a, **k):
    try: print(f(*a, **k))
    except Exception as e: print(type(e).__name__, e)
r(hmac.new, b"k", b"m", "nope"); r(hmac.new, b"k", b"m", "shake_128"); r(hmac.new, b"k", b"m"); r(hmac.new, "k", b"m", "md5"); r(hmac.compare_digest, "é", "a"); r(hmac.compare_digest, 1, b"")

import base64, binascii
s = b"hello world\xff\xfe\x00" * 3
for n in ("b64encode", "standard_b64encode", "urlsafe_b64encode", "b32encode", "b32hexencode", "b16encode", "a85encode", "b85encode", "z85encode", "encodebytes"):
    e = getattr(base64, n)(s); d = getattr(base64, n.replace("encode", "decode"))(e); print(n, e, d == s)
for f in (lambda: base64.b64decode("ab"), lambda: base64.b64decode("ab==", validate=True), lambda: base64.b64decode("a$b=", validate=True), lambda: base64.b32decode("a"), lambda: base64.b32decode("aa======", casefold=True), lambda: base64.b16decode("0g"), lambda: base64.b64encode("x"), lambda: base64.b64encode(s, b"!?"), lambda: base64.a85encode(b"\0" * 8, foldspaces=True, adobe=True), lambda: base64.b85decode("}}}}}"), lambda: base64.b64encode(s, wrapcol=20)):
    try: print(f())
    except Exception as e: print(type(e).__name__, e)
print(binascii.crc32(s), binascii.crc_hqx(s, 0), binascii.hexlify(s, ":"), binascii.b2a_qp(s), binascii.a2b_hex("00ff"), binascii.b2a_uu(b"abc"))
import random, secrets
random.seed("text"); print(random.random()); random.seed(b"b"); print(random.random()); random.seed(-7); print(random.random())
print(len(secrets.token_bytes(5)), len(secrets.token_hex(4)), secrets.randbelow(1), secrets.choice([7]), secrets.compare_digest("a", "a"), len(secrets.token_urlsafe(16)), secrets.randbits(3) < 8)
for n in ("md5", "sha1", "sha256", "sha512", "sha3_256", "blake2b", "blake2s"):
    f = getattr(hashlib, n)
    for a, k in (((None,), {}), ((), {"data": None}), ((5,), {}), (("x",), {}), ((), {})):
        try: print(n, f(*a, **k).hexdigest())
        except TypeError as e: print(n, e)
for a in (("sha256", None), ("sha256", 5), ("sha256",)):
    try: print(hashlib.new(*a).hexdigest())
    except TypeError as e: print(e)
