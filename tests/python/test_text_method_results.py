"""What a text method may return, and an instance of a str subclass as the name of an encoding, as in CPython."""

from tests.python.cpython_comparison import run_both

PROGRAM = '''
class Shown:
    def __init__(self, result): self.result = result
    def __str__(self): return self.result
    __repr__ = __str__
    def __format__(self, spec): return self.result
class Text(str): pass
class Loud(str):
    def __str__(self): return Shown.__str__
def attempt(call):
    try: print(repr(call()))
    except Exception as error: print(type(error).__name__, error)
for result in (3, None, b"", 1 << 70, Shown("x")):
    shown = Shown(result)
    for call in (lambda: str(shown), lambda: repr(shown), lambda: ascii(shown), lambda: format(shown, ""), lambda: f"{shown}",
                 lambda: f"{shown!r:>8}", lambda: "%s" % shown, lambda: "%r" % (shown,), lambda: "{}".format(shown),
                 lambda: "{0!r}".format(shown), lambda: print(shown), lambda: str([shown]), lambda: str({1: shown}), lambda: Text(shown)):
        attempt(call)
attempt(lambda: str(Loud("x")))
utf, strict, bad = Text("utf-8"), Text("strict"), Text("nothing")
for call in (lambda: str(b"\\xc3\\xa4", encoding=utf), lambda: str(b"x", errors=3), lambda: Text(b"x", utf, strict),
             lambda: Text(b"x", bad),
             lambda: bytes("\\xe4", utf), lambda: bytes("\\xe4", encoding=Text("ascii"), errors=Text("ignore")), lambda: bytes("x", 3),
             lambda: bytearray(Text("\\xe4"), utf, strict),
             lambda: str(Text("x"), utf), lambda: bytes(b"x", utf), lambda: bytes(3, errors=strict)):
    attempt(call)
'''


def test_text_method_results(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, PROGRAM)
