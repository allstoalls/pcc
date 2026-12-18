"""hmac honours digestmod, hashlib.pbkdf2_hmac exists, json.loads accepts bytes.

Specifications: RFC 2104 / RFC 4231 (HMAC), RFC 8018 section 5.2 and RFC 6070
(PBKDF2-HMAC), and the CPython ``json.loads`` contract for bytes/bytearray
input (UTF-8/16/32 detection, BOM handling). Each program is compared with
CPython's output.
"""

import subprocess
import sys

from pcc.frontends.python.pipeline import compile_python


def _compile_and_compare(tmp_path, runtime_archive, name, program):
    source = tmp_path / (name + ".py")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True,
                              text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / name
    compile_python(str(source), str(binary), backend="self",
                   runtime_archive=str(runtime_archive))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    assert result.stdout == expected.stdout


def test_hmac_uses_requested_digest(tmp_path, pcc_runtime_archive):
    _compile_and_compare(tmp_path, pcc_runtime_archive, "hmac_digests", '''
import hashlib
import hmac


def main():
    key = b"key"
    msg = b"The quick brown fox jumps over the lazy dog"
    print(hmac.new(key, msg, hashlib.sha256).hexdigest())
    print(hmac.new(key, msg, "sha256").hexdigest())
    print(hmac.new(key, msg, hashlib.sha1).hexdigest())
    print(hmac.new(key, msg, "sha1").hexdigest())
    print(hmac.new(key, msg, hashlib.md5).hexdigest())
    print(hmac.new(key, msg, "sha224").hexdigest())
    # RFC 4231 test case 6: key longer than the block size
    print(hmac.new(b"\\xaa" * 131, b"Test Using Larger Than Block-Size Key - Hash Key First",
                   hashlib.sha256).hexdigest())
    h = hmac.new(key, None, hashlib.sha256)
    h.update(msg[:10])
    h.update(msg[10:])
    print(h.hexdigest(), h.digest_size, h.name)
    copied = h.copy()
    copied.update(b"!")
    print(h.hexdigest() != copied.hexdigest())
    print(hmac.digest(key, msg, "sha256").hex())
    print(hmac.compare_digest(b"abc", b"abc"), hmac.compare_digest(b"abc", b"abd"),
          hmac.compare_digest(b"abc", b"ab"), hmac.compare_digest("abc", "abc"),
          hmac.compare_digest(bytearray(b"x"), b"x"))
    try:
        hmac.new(key, msg)
    except TypeError:
        print("TypeError: digestmod required")
    try:
        hmac.compare_digest("abc", b"abc")
    except TypeError:
        print("TypeError: mixed str and bytes")


main()
''')


def test_pbkdf2_hmac_vectors(tmp_path, pcc_runtime_archive):
    _compile_and_compare(tmp_path, pcc_runtime_archive, "pbkdf2_vectors", '''
import hashlib


def main():
    # RFC 6070 (PBKDF2-HMAC-SHA1)
    print(hashlib.pbkdf2_hmac("sha1", b"password", b"salt", 1).hex())
    print(hashlib.pbkdf2_hmac("sha1", b"password", b"salt", 2).hex())
    print(hashlib.pbkdf2_hmac("sha1", b"password", b"salt", 4096).hex())
    print(hashlib.pbkdf2_hmac("sha1", b"passwordPASSWORDpassword",
                              b"saltSALTsaltSALTsaltSALTsaltSALTsalt", 4096, 25).hex())
    print(hashlib.pbkdf2_hmac("sha1", b"pass\\x00word", b"sa\\x00lt", 4096, 16).hex())
    # SHA-256, including a derived key longer than one digest
    print(hashlib.pbkdf2_hmac("sha256", b"password", b"salt", 4096).hex())
    print(hashlib.pbkdf2_hmac("sha256", b"pencil", b"W22ZaJ0SNY7soEsUEjb6gQ==", 4096, 64).hex())
    print(hashlib.pbkdf2_hmac("sha256", bytearray(b"pw"), memoryview(b"salt"), 3).hex())
    print(hashlib.pbkdf2_hmac("md5", b"p" * 100, b"s", 2).hex())
    for bad in [("sha256", b"p", b"s", 0, None), ("sha256", b"p", b"s", 1, 0)]:
        try:
            hashlib.pbkdf2_hmac(*bad)
        except ValueError:
            print("ValueError")
    try:
        hashlib.pbkdf2_hmac("sha256", "text", b"s", 1)
    except TypeError:
        print("TypeError")


main()
''')


def test_json_loads_accepts_bytes(tmp_path, pcc_runtime_archive):
    _compile_and_compare(tmp_path, pcc_runtime_archive, "json_bytes", '''
import json


def main():
    print(json.loads(b'{"a": [1, "\\\\u00e9", null], "b": "\\xc3\\xa9"}'))
    print(json.loads(bytearray(b"[true, 2.5]")))
    print(json.loads(b"\\xef\\xbb\\xbf{\\"bom\\": 1}"))
    print(json.loads('{"s": 1}'))
    payload = bytes(b'{"nextlsn":"0/16B3748","change":[{"kind":"insert"}]}')
    print(json.loads(payload[0:len(payload)]))
    try:
        json.loads(42)
    except TypeError:
        print("TypeError")
    try:
        json.loads("\\ufeff{}")
    except json.JSONDecodeError:
        print("JSONDecodeError: str BOM")


main()
''')
