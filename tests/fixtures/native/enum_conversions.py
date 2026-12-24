# Enums that a decorator makes of a plain class, and enums made of a module's constants.
import enum
from enum import _simple_enum, IntEnum, StrEnum, IntFlag, Enum, KEEP, auto
@_simple_enum(IntEnum)
class Status:
    """codes"""
    def __new__(cls, value, phrase, description=""):
        obj = int.__new__(cls, value)
        obj._value_ = value
        obj.phrase = phrase
        obj.description = description
        return obj
    @property
    def is_success(self): return 200 <= self <= 299
    CONTINUE = 100, "Continue", "Request received"
    OK = 200, "OK"
    GOOD = 200, "OK"
@_simple_enum(StrEnum)
class Method:
    GET = "GET"
    PUT = auto()
@enum._simple_enum(enum.IntFlag, boundary=enum.KEEP)
class Flags:
    A = 1
    B = 2
    AB = A | B
@_simple_enum(Enum)
class Safe:
    safe = "x"
    unknown = None
for c in (Status, Method, Flags, Safe):
    print(c, c.__bases__, c.__mro__[1].__name__, c.__doc__, list(c), c.__members__.keys())
print(Status.OK.phrase, Status(100).description, Status.OK.is_success, Status.CONTINUE.is_success, Status.OK == 200, repr(Status.OK), str(Status.OK), f"{Status.OK}")
print(Flags(5), Flags.A | Flags.B, ~Flags.A, Flags(8) | 1, Status.GOOD is Status.OK, Safe.unknown.value)
print(isinstance(Status.OK, int), type(Status), type(Status.OK), Method.PUT.upper(), hash(Method.GET) == hash("GET"))
import sys
A_ONE, A_TWO, B_THREE = 1, 2, 3
Kind = IntEnum._convert_("Kind", __name__, lambda n: n.startswith("A_") or n.startswith("B_T"))
print(Kind, list(Kind), repr(sys.modules[__name__].A_TWO), Kind.B_THREE, sys.modules[__name__].A_ONE is Kind.A_ONE)
F = IntFlag._convert_("Fl", __name__, lambda n: n.startswith("A_"), as_global=True)
print(list(F), F.A_ONE | F.A_TWO, A_ONE)
