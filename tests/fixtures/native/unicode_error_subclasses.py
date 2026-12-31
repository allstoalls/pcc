"""UnicodeDecodeError, UnicodeEncodeError, UnicodeTranslateError and classes over them."""
import copy
import gc


def show(label, made):
    try:
        print(label, made())
    except BaseException as error:
        print(label, "raised", type(error).__name__, error)


def members(error):
    return error.args, error.encoding, error.object, error.start, error.end, error.reason


class Forward(UnicodeDecodeError):
    def __init__(self, *args):
        super().__init__(*args)


class Decode(UnicodeDecodeError):
    def __init__(self, reason):
        super().__init__("ascii", b"abc", 0, 1, reason)
        self.note = self.reason + "!"


class Encode(UnicodeEncodeError):
    def __init__(self, reason):
        UnicodeEncodeError.__init__(self, "ascii", "abc", 0, 2, reason)


class Translate(UnicodeTranslateError):
    def __init__(self, reason, start=0):
        super().__init__("a\u0100\U00010000", start, start + 1, reason)


class Mixin:
    pass


class Mixed(UnicodeDecodeError, Mixin):
    def __init__(self, reason):
        super().__init__("ascii", b"abc", 1, 3, reason)


class PlainDecode(UnicodeDecodeError):
    pass


class PlainEncode(UnicodeEncodeError):
    pass


class PlainTranslate(UnicodeTranslateError):
    pass


class PlainUnicode(UnicodeError):
    def __init__(self, *args):
        super().__init__(*args)


class Late(UnicodeDecodeError):
    def __init__(self):
        pass


class LateSet(UnicodeEncodeError):
    def __init__(self, reason):
        self.reason = reason
        self.end = 3
        self.start += 1


class Text(UnicodeDecodeError):
    def __str__(self):
        return "<" + super().__str__() + ">"


class New(UnicodeDecodeError):
    def __new__(cls, first):
        return super().__new__(cls, first, 5)

    def __init__(self, first):
        pass


def initializers():
    show("forward", lambda: members(Forward("ascii", b"abc", 0, 1, "r")))
    show("forward few", lambda: Forward("ascii"))
    show("decode", lambda: (str(Decode("why")), members(Decode("why")), Decode("why").note))
    show("encode", lambda: (str(Encode("why")), members(Encode("why"))))
    show("translate", lambda: [str(Translate("why", start)) for start in range(-1, 4)])
    show("translate members", lambda: members(Translate("why")))
    show("mixed", lambda: (str(Mixed("why")), members(Mixed("why"))))
    show("wrong reason", lambda: Decode(5))
    show("unicode", lambda: PlainUnicode("abc", 0).args)
    show("late", lambda: (members(Late()), str(Late()), repr(Late())))
    show("late set", lambda: (members(LateSet("late")), str(LateSet("late"))))
    show("text", lambda: str(Text("ascii", b"abc", 0, 1, "r")))
    show("new", lambda: (members(New(1)), str(New(1)), repr(New(1))))


def inherited():
    for made in (PlainDecode, PlainEncode, PlainTranslate):
        name = made.__name__
        data = b"abc" if made is PlainDecode else "abc"
        first = () if made is PlainTranslate else ("ascii",)
        show(name, lambda: (str(made(*first, data, 0, 1, "r")), repr(made(*first, data, 0, 2, "r"))))
        show(name + " members", lambda: members(made(*first, data, 0, 2, "r")))
        show(name + " none", lambda: made())
        show(name + " kind", lambda: made(*first, 5, 0, 1, "r"))
        show(name + " keyword", lambda: made(*first, data, 0, 1, reason="r"))
    error = PlainDecode("ascii", b"abc", 0, 1, "r")
    show("again", lambda: (error.__init__("utf-8", b"x", 0, 1, "again"), str(error), members(error)))
    show("again by base", lambda: (UnicodeDecodeError.__init__(error, "ascii", b"xy", 0, 2, "base"), str(error)))
    show("again fails", lambda: error.__init__("utf-8", b"x", 0))
    show("kept", lambda: members(error))
    show("wrong object", lambda: UnicodeDecodeError.__init__(ValueError(1), "utf-8", b"x", 0, 1, "again"))
    show("str of base", lambda: UnicodeDecodeError.__str__(error))
    show("super str", lambda: super(PlainDecode, error).__str__())
    show("copy", lambda: (str(copy.copy(error)), members(copy.copy(error))))


def builtin():
    show("plain", lambda: members(UnicodeTranslateError("abc", 0, 1, "r")))
    show("texts", lambda: (str(UnicodeTranslateError("abc", 0, 1, "r")), str(UnicodeTranslateError("abc", 0, 2, "r"))))
    show("repr", lambda: repr(UnicodeTranslateError("abc", 0, 2, "r")))
    show("few", lambda: UnicodeTranslateError("abc"))
    show("kinds", lambda: UnicodeTranslateError(1, 2, 3, "r"))
    show("kind of reason", lambda: UnicodeTranslateError("a", 2, 3, 4))
    show("kind of start", lambda: UnicodeTranslateError("a", "b", 3, "c"))
    show("few encode", lambda: UnicodeEncodeError("abc"))
    show("kinds encode", lambda: UnicodeEncodeError("a", b"b", 3, 4, "c"))
    show("no decode", lambda: UnicodeDecodeError())
    show("order", lambda: UnicodeDecodeError("a", 1, 2, 3, 4))
    show("order again", lambda: UnicodeDecodeError("a", 1, 2, "x", "r"))
    show("array", lambda: members(UnicodeDecodeError("a", bytearray(b"xy"), 0, 1, "r")))
    show("ends", lambda: str(UnicodeDecodeError("ascii", b"abc", -5, 100, "r")))
    show("ends members", lambda: members(UnicodeDecodeError("ascii", b"abc", -5, 100, "r")))
    show("empty", lambda: str(UnicodeDecodeError("ascii", b"", 0, 1, "r")))
    made = UnicodeDecodeError.__new__(UnicodeDecodeError, 1, 2)
    show("made", lambda: (members(made), str(made), repr(made)))
    made.reason = "why"
    show("one member", lambda: (members(made), str(made)))
    made.object, made.start, made.end = b"xyz", 1, 2
    show("no encoding", lambda: str(made))
    made.encoding = "utf-8"
    show("all members", lambda: (members(made), str(made)))


def changed(error, name, *value):
    if value:
        setattr(error, name, value[0])
    else:
        delattr(error, name)
    return members(error), str(error)


def attributes():
    names = ("encoding", "object", "start", "end", "reason")
    for name in names + ("args",):
        show("without " + name, lambda: changed(UnicodeDecodeError("ascii", b"abc", 0, 1, "r"), name))
        show("without own " + name, lambda: changed(Decode("r"), name))
    for name in names:
        for value in (None, 1, "s", b"b", 1.5, True):
            show(name + " " + repr(value), lambda: changed(Decode("r"), name, value))
    show("on classes", lambda: ["__init__" in vars(made) and "__str__" in vars(made) and "reason" in vars(made)
                                for made in (UnicodeDecodeError, UnicodeEncodeError, UnicodeTranslateError)])
    show("not on the instance", lambda: vars(Decode("r")))
    show("missing", lambda: UnicodeError("a").reason)


def raised():
    for text in ("decode", "encode", "translate", "bare"):
        try:
            if text == "decode":
                raise Decode("why")
            if text == "encode":
                raise Encode("why")
            if text == "translate":
                raise UnicodeTranslateError("abc", 1, 2, "why")
            raise UnicodeTranslateError
        except UnicodeError as error:
            print(text, type(error).__name__, error, error.start, error.reason)
        except TypeError as error:
            print(text, type(error).__name__, error)
    try:
        b"a\xffb".decode("ascii")
    except UnicodeDecodeError as error:
        print(members(error))
        error.__init__("other", b"zz", 0, 2, "again")
        print(error, members(error))


def collected():
    made = []
    for index in range(3000):
        error = Decode("r" + str(index))
        error.object = b"x" * (index % 7 + 1)
        error.me = error
        if index % 100 == 0:
            made.append(error)
    gc.collect()
    print(len(made), members(made[7]), str(made[-1]), made[3].me is made[3])


initializers()
inherited()
builtin()
attributes()
raised()
collected()
