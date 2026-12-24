"""print() of an exception writes its str(), also after its members change."""


def syntax_errors(kind):
    try:
        raise SyntaxError("m", ("a/f.py", 3, 4, "t"))
    except kind as error:
        print(error)
        print(error, 1, str(error), f"{error}", "%s" % error)
    error = SyntaxError("m")
    print(error)
    error.lineno = 4
    print(error, str(error), error.lineno)
    error.filename = "q/r"
    print(error)
    error.msg = 5
    print(error)
    error = SyntaxError("m", ("a/f.py", 3, 4, "t"))
    error.lineno = None
    print(error)
    del error.filename
    print(error, error.filename)


syntax_errors(SyntaxError)
syntax_errors(Exception)
try:
    exec("def f[T, T](): pass", {})
except Exception as error:
    print(error)
for error in (KeyError("a"), KeyError("a", 1), ValueError(), ValueError(None), ValueError((1,)), OSError(2, "x", "y"),
              ImportError("i", name="n"), UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad"), ExceptionGroup("g", [KeyError(1)])):
    print(error)
    print([error], str(error))
