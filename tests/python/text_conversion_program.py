import re


class S(str):
    def __repr__(self):
        return "S<" + str.__repr__(self) + ">"


class B(bytes):
    def __repr__(self):
        return "B<>"


class SI(str):
    def __int__(self):
        return 77

    def __float__(self):
        return 7.5


class SX(str):
    def __index__(self):
        return 78


def show(label, call):
    try:
        text = repr(call())
    except Exception as error:
        text = type(error).__name__ + " " + str(error)
    print(label, re.sub("<memory at 0x[0-9a-fA-F]+>", "<memory>", text))


def dyn(value):
    return value


for value in (S("12"), S(" 1_2 "), S("x1"), S(""), B(b"12"), B(b"1x"), SI("5"), SX("5"), bytearray(b"31"), memoryview(b"32"), memoryview(b"z"), S("1\0"), B(b"1\0")):
    show("int", lambda: int(dyn(value)))
    show("float", lambda: float(dyn(value)))
    show("complex", lambda: complex(dyn(value)))
    show("int16", lambda: int(dyn(value), 16))
    show("int16k", lambda: int(dyn(value), base=16))
    show("int1", lambda: int(dyn(value), 1))
    show("str", lambda: str(dyn(value)))
    show("strenc", lambda: str(dyn(value), "ascii"))
    show("strencerr", lambda: str(dyn(value), "ascii", "replace"))
    show("strutf", lambda: str(dyn(value), encoding="utf-8"))
    show("bytes", lambda: bytes(dyn(value)))
    show("bytesenc", lambda: bytes(dyn(value), "utf-8"))
    show("bytearray", lambda: bytearray(dyn(value)))
for value in (5, 5.5, None, [1], "2.5", "0x10", b"0x10", object):
    show("int", lambda: int(dyn(value)))
    show("float", lambda: float(dyn(value)))
    show("complex", lambda: complex(dyn(value)))
    show("int16", lambda: int(dyn(value), 16))
    show("strenc", lambda: str(dyn(value), "ascii"))
    show("bytesenc", lambda: bytes(dyn(value), "utf-8"))
