"""Two surrogates side by side in a literal stay two characters.

https://docs.python.org/3/reference/lexical_analysis.html#escape-sequences
"""
from tests.python.program_comparison import assert_same_as_cpython


PROGRAM = r'''
a = "\ud83d\ude00"
print(len(a), ascii(a), a == "\U0001f600", [hex(ord(c)) for c in a])
b = chr(0xd83d) + chr(0xde00)
print(len(b), ascii(b), b == "\U0001f600", b == a)
c = b"\xed\xa0\xbd\xed\xb8\x80".decode("utf-8", "surrogatepass")
print(len(c), ascii(c), c == a, a.encode("utf-16-le", "surrogatepass"), a.encode("utf-8", "surrogatepass"))
d = "".join(["\ud83d", "\ude00"])
print(len(d), d == a, a.replace("\ude00", "x") == "\ud83dx", a[0] == "\ud83d", a.find("\ude00"))
print(f"{chr(0xd83d)}{chr(0xde00)}" == a, "\ud83d%s" % "\ude00" == a, {a: 1}.get(b), hash(a) == hash(b))

print(ascii(f"\ud83d\ude00{1}\ud83d\ude00"), ascii({"\ud83d\ude00": "\ude00\ud83d"}), ascii("\u00e9\ud83d\ude00\U0001f600"))
'''


def test_a_pair_is_not_joined(tmp_path, pcc_runtime_archive, python_program_compiler):
    assert_same_as_cpython(tmp_path, {"main.py": PROGRAM}, python_program_compiler, pcc_runtime_archive)
