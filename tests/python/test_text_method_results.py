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
for result in (3, None, b"", 1 << 70, Shown("x"), Text("text"), Text("\u00e4")):
    shown = Shown(result)
    for call in (lambda: str(shown), lambda: repr(shown), lambda: ascii(shown), lambda: format(shown, ""), lambda: f"{shown}",
                 lambda: f"{shown!r:>8}", lambda: "%s" % shown, lambda: "%r" % (shown,), lambda: "{}".format(shown),
                 lambda: "{0!r}".format(shown), lambda: print(shown), lambda: str([shown]), lambda: str({1: shown}), lambda: Text(shown)):
        attempt(call)
attempt(lambda: str(Loud("x")))
utf, strict, bad = Text("utf-8"), Text("strict"), Text("nothing")
for call in (lambda: str(b"\\xc3\\xa4", encoding=utf), lambda: str(b"x", errors=3), lambda: Text(b"x", utf, strict),
             lambda: Text(b"x", bad), lambda: str(b"\\xff", utf, strict), lambda: str(b"\\xff", utf, Text("replace")), lambda: str(b"x", bad),
             lambda: b"x".decode(utf, strict), lambda: "x".encode(utf, strict), lambda: b"x".decode(bad), lambda: b"x".decode(3),
             lambda: bytes("\\xe4", utf), lambda: bytes("\\xe4", encoding=Text("ascii"), errors=Text("ignore")), lambda: bytes("x", 3),
             lambda: bytearray(Text("\\xe4"), utf, strict),
             lambda: str(Text("x"), utf), lambda: bytes(b"x", utf), lambda: bytes(3, errors=strict)):
    attempt(call)
import io, os
out = io.StringIO()
print(Shown(Text("into a file")), Text("itself"), sep=Text("-"), end=Text("!"), file=out)
print(out.getvalue())
os.environ[Text("NAME_OF_A_TEXT")] = Text("value")
print(os.getenv(Text("NAME_OF_A_TEXT")), os.environ["NAME_OF_A_TEXT"])
class Failure(Exception):
    def __str__(self): return Text("why")
    __repr__ = __str__
print(Failure(), [Failure()], (Failure(),), {Failure()}, {1: Failure()}, f"{Failure()!r:>5}", "%5s" % Failure(), "{:<5}|".format(str(Failure())))
'''


def test_text_method_results(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, PROGRAM)
