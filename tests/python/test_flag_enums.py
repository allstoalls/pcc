"""``enum``'s own classes: Flag, IntFlag, StrEnum, unique, verify and enums
whose base or members come from another module."""
from __future__ import annotations

import pytest

from tests.python.test_unproven_receiver_field_access import _run_both


_FLAGS = '''
from enum import Flag, IntFlag, StrEnum, Enum, IntEnum, auto, unique

class Perm(Flag):
    R = 4
    W = 2
    X = 1
    RWX = R | W | X

class Auto(Flag):
    A = auto()
    B = auto()
    C = auto()
    AB = A | B

class Msg(IntFlag):
    NONE = 0
    ENC = 1
    COMMIT = 2
    AUTH = 4

class S(StrEnum):
    LOW = auto()
    HIGH = "High"

@unique
class U(Enum):
    A = 1
    B = 2

def show(f):
    try:
        print(f())
    except Exception as e:
        print(type(e).__name__, e)

for f in (
    lambda: Perm.R, lambda: repr(Perm.R | Perm.W), lambda: str(Perm.R | Perm.X), lambda: ~Perm.R,
    lambda: Perm.R & Perm.W, lambda: bool(Perm.R & Perm.W), lambda: Perm.R in Perm.RWX, lambda: list(Perm.RWX),
    lambda: Perm(6), lambda: Perm(8), lambda: Perm(0), lambda: len(Perm.RWX), lambda: list(Perm), lambda: Perm.RWX.name,
    lambda: (Perm.R | Perm.W).name, lambda: Perm.R ^ Perm.RWX, lambda: Perm(6) is (Perm.R | Perm.W),
    lambda: Auto.AB, lambda: Auto.C.value, lambda: list(Auto), lambda: ~Auto.A,
    lambda: Msg.ENC | Msg.AUTH, lambda: Msg.ENC | 8, lambda: Msg(9), lambda: Msg.ENC + 1, lambda: str(Msg.ENC), lambda: repr(Msg(8)),
    lambda: ~Msg.ENC, lambda: Msg.ENC == 1, lambda: Msg.NONE, lambda: f"{Msg.ENC:>4}", lambda: 1 | Msg.AUTH, lambda: Msg.AUTH & 5,
    lambda: S.LOW, lambda: repr(S.LOW), lambda: S("High"), lambda: S.LOW == "low", lambda: S.HIGH.upper(), lambda: f"{S.LOW:>5}|",
    lambda: U.A, lambda: isinstance(U.A, Enum), lambda: isinstance(Perm.R, Flag), lambda: isinstance(3, Enum), lambda: issubclass(U, Enum),
):
    show(f)
'''

_SURFACE = '''
import copy
import pickle
import enum
from enum import (CONFORM, CONTINUOUS, EJECT, KEEP, NAMED_FLAGS, STRICT, UNIQUE, Enum, EnumMeta,
                  EnumType, Flag, FlagBoundary, IntEnum, IntFlag, ReprEnum, StrEnum, auto, member,
                  nonmember, show_flag_values, unique, verify)


def show(f):
    try:
        print(f())
    except Exception as e:
        print(type(e).__name__, str(e).split(" at 0x")[0])


class Bound(Flag, boundary=CONFORM):
    A = 1
    B = 2
    D = 8


class Gone(Flag, boundary=EJECT):
    A = 1
    B = 4


class Kept(Flag, boundary=KEEP):
    A = 1
    B = 4


class Tight(IntFlag, boundary=STRICT):
    A = 1
    B = 2


class Backward(Flag):
    HIGH = 4
    LOW = 1
    MID = 2
    ALL = -1


for c in (Bound, Gone, Kept, Tight, Backward):
    show(lambda: (repr(c), list(c), len(c), list(c.__members__), c._boundary_))
    for v in (0, 3, 5, 15, 16, -1, -3, "x"):
        show(lambda: repr(c(v)))
        show(lambda: str(c(v)))
    a = list(c)[0]
    for f in (lambda: ~a, lambda: a | 1, lambda: 1 | a, lambda: a & 1, lambda: a ^ a, lambda: bool(a ^ a),
              lambda: a in a, lambda: 1 in a, lambda: list(a | list(c)[1]), lambda: hash(a) == hash(copy.deepcopy(a)),
              lambda: 1 in c, lambda: 64 in c, lambda: a in c, lambda: "q" in c):
        show(f)


class Color(StrEnum):
    RED = auto()
    GREEN = "g"
    BLUE = auto()

    @property
    def shout(self):
        return self.value.upper() + "!"


for f in (lambda: Color.RED.shout, lambda: "-".join(Color), lambda: Color("blue"), lambda: Color.RED < Color.GREEN,
          lambda: {Color.RED: 1}["red"], lambda: isinstance(Color.RED, str), lambda: "%s %r" % (Color.RED, Color.RED),
          lambda: Color.GREEN + "x", lambda: Color.GREEN.name, lambda: sorted(Color)):
    show(f)


def bad_str():
    class Bad(StrEnum):
        A = 1


def bad_unique():
    @unique
    class Twice(Enum):
        A = 1
        B = 2
        C = 1
        D = 2


def bad_verify():
    @verify(UNIQUE, CONTINUOUS)
    class Hole(IntEnum):
        A = 1
        B = 2
        E = 5


def bad_flags():
    @verify(NAMED_FLAGS)
    class F(Flag):
        A = 1
        B = 2
        C = 12
        D = 16 | 1


def good_verify():
    @verify(UNIQUE, CONTINUOUS)
    class Fine(IntEnum):
        A = 1
        B = 2
    return list(Fine)


def bad_repr():
    class R(ReprEnum):
        A = 1


def bad_extend():
    class Sub(Color):
        PINK = auto()


def bad_order():
    class O(Flag):
        _order_ = "B A"
        A = 1
        B = 2


for f in (bad_str, bad_unique, bad_verify, bad_flags, good_verify, bad_repr, bad_extend, bad_order):
    show(f)


class Mixed(Enum):
    X = 1
    LIMIT = nonmember(10)

    @member
    def act(self=None):
        return 5

    def plain(self):
        return self.LIMIT


for f in (lambda: list(Mixed)[0], lambda: Mixed.LIMIT, lambda: len(Mixed), lambda: Mixed.X.plain(), lambda: Mixed.act.value()):
    show(f)


class Named(Enum):
    name = 1
    value = 2
    other = 3


for f in (lambda: Named.name, lambda: Named.value, lambda: Named.name.name, lambda: Named.value.value, lambda: Named.other.name):
    show(f)

Made = Enum("Made", "ONE TWO THREE", module=__name__)
From = Enum("From", [("A", 10), ("B", 20)])
Mapped = IntEnum("Mapped", {"A": 1, "B": 5})
Start = Enum("Start", ["A", "B"], start=7)
Flags = Flag("Flags", "R W X")
Ints = IntFlag("Ints", "R, W, X")
Typed = Enum("Typed", "a b", type=str)
Texts = StrEnum("Texts", "ONE TWO")
for c in (Made, From, Mapped, Start, Flags, Ints, Texts):
    show(lambda: (repr(c), c.__name__, c.__bases__, type(c) is EnumType, list(c), [str(m) for m in c], c.__module__))
show(lambda: list(Typed))
show(lambda: Enum("Empty", ()))
show(lambda: len(Enum("Empty", ())))
show(lambda: Enum(3))
show(lambda: Flags.R | Flags.X)
show(lambda: pickle.loads(pickle.dumps(Color.RED)) is Color.RED)
show(lambda: pickle.loads(pickle.dumps(Bound.A | Bound.B)) is Bound.A | Bound.B)
show(lambda: isinstance(Color, EnumMeta))
show(lambda: EnumMeta is EnumType)
show(lambda: (isinstance(Color.RED, Enum), isinstance(Color.RED, StrEnum), isinstance(Bound.A, Enum), isinstance(1, Enum), isinstance(Color.RED, ReprEnum)))
show(lambda: (issubclass(Color, Enum), issubclass(IntFlag, Flag), issubclass(int, Enum)))
show(lambda: [c.__name__ for c in Tight.__mro__])
show(lambda: Color.__members__)
show(lambda: show_flag_values(13))
show(lambda: (FlagBoundary.KEEP, repr(KEEP), str(STRICT), list(FlagBoundary)))
show(lambda: enum.auto())
show(lambda: enum.Enum is Enum)
show(lambda: (Enum.__module__, Enum.__name__, repr(Enum), repr(Flag), repr(IntFlag), repr(EnumType)))
show(lambda: [n for n in dir(Bound) if n[0] != "_"])


def change():
    Color.__members__["X"] = 1


show(change)
'''

_BASES = '''
import enum


class TypeEnum(enum.IntEnum):
    @classmethod
    def _missing_(cls, value):
        obj = int.__new__(cls, value)
        obj._value_ = value
        obj._name_ = "Unknown%d" % value
        return obj

    def __repr__(self):
        return "%s(%d)" % (self.name, self.value)

    @property
    def twice(self):
        return self.value * 2


class MsgFlag(enum.IntFlag):
    Response = 0x20
    Version = 0x10
    Higher = 0x40


class Tagged(enum.Enum):
    def _generate_next_value_(name, start, count, last_values):
        return name.lower()


class Plain(enum.Enum):
    pass


class Text(str, enum.Enum):
    def shout(self):
        return self.value.upper()
'''

_OVER_BASES = '''
import enum
import lib
from enum import auto, unique
from lib import TypeEnum


class Proto(TypeEnum):
    IKE = 1
    AH = 2
    ESP = 3
    ESP2 = 3


class Payload(lib.TypeEnum):
    NONE = 0
    SA = 33
    KE = SA + 1

    def longer(self):
        return self.name + "!" * self.value

    @staticmethod
    def st():
        return "st"

    @classmethod
    def first(cls):
        return next(iter(cls))


class Names(lib.Tagged):
    RED = auto()
    GREEN = auto()


class Sides(lib.Plain):
    LEFT = auto()
    RIGHT = auto()
    BOTH = (1, 2)


@unique
class Words(lib.Text):
    A = "a"
    B = "b"


def attempt(f):
    try:
        print(f())
    except Exception as e:
        print(type(e).__name__, e)


print(Proto.IKE, repr(Proto.IKE), Proto(2), Proto(9), repr(Proto(9)), Proto(9).name, Proto.ESP2 is Proto.ESP)
print(list(Proto), len(Proto), Proto["AH"], Proto.IKE + 1, Proto.ESP.twice, "AH" in Proto.__members__)
print(list(Payload), Payload.KE.longer()[:4], Payload.st(), Payload.first(), Payload.KE.value, Payload(0))
print(list(Names), list(Sides), Words.A.shout(), Words("b"), Words.A == "a", list(Words))
print(isinstance(Proto.IKE, enum.IntEnum), isinstance(Proto.IKE, enum.Enum), isinstance(Proto.IKE, int),
      issubclass(Proto, TypeEnum), isinstance(3, enum.Enum), type(Proto).__name__, type(Proto) is enum.EnumType)
print(lib.MsgFlag.Response | lib.MsgFlag.Version, repr(lib.MsgFlag(0x30)), lib.MsgFlag.Response in lib.MsgFlag(0x30), int(~lib.MsgFlag.Version))
attempt(lambda: Sides(7))
attempt(lambda: Proto["NO"])
attempt(lambda: setattr(Proto, "IKE", 4))


def extend():
    class Bigger(Proto):
        X = 5


attempt(extend)


def twice():
    @unique
    class Dup(lib.Plain):
        A = 1
        B = 1


attempt(twice)
d = {Proto.IKE: "x", Names.RED: "y"}
print(d[Proto.IKE], d[1], d[Names.RED], hash(Proto.IKE) == hash(1), {Proto.AH, 2})
print("%d %s" % (Proto.AH, Proto.AH), f"{Proto.AH} {Proto.AH:03d} {Names.RED} {Words.A}", str(Names.RED), format(Proto.AH))
print(Proto, repr(lib.TypeEnum), Proto.__name__, Proto.__module__, list(reversed(Proto)), bool(Proto))
'''

_LITERALS = '''
from enum import Enum, IntEnum


class Color(Enum):
    RED = "r"
    BLUE = "b"


class Level(IntEnum):
    LOW = 1
    HIGH = 2


class Word(str, Enum):
    A = "a"
'''

_LITERALS_USED = '''
from enum import Enum, IntEnum, EnumType, Flag
from lib import Color, Level, Word


def kind(x):
    if isinstance(x, Enum):
        return "enum", x.name, x.value
    return "other", x


for x in (Color.RED, Level.LOW, Word.A, 1, "a", None):
    print(kind(x), isinstance(x, IntEnum), isinstance(x, (IntEnum, str)), isinstance(x, Flag))
print(issubclass(Color, Enum), issubclass(Level, IntEnum), issubclass(Color, IntEnum), issubclass(int, Enum), issubclass(Word, str))
print(Color, repr(Level), Color("b"), Level(2), Color["RED"], list(Color), len(Level), Color.RED in Color)
print(list(reversed(Color)), str(Color), f"{Level}", [Color, Level])
'''


@pytest.mark.integration
@pytest.mark.parametrize("main, lib", (
    (_FLAGS, ""), (_SURFACE, ""), (_OVER_BASES, _BASES), (_LITERALS_USED, _LITERALS),
), ids=("flags", "surface", "imported_base", "literals_of_another_module"))
def test_enum_behaves_as_in_cpython(tmp_path, threaded_pcc_runtime_archive, main, lib):
    names = ["main"]
    (tmp_path / "main.py").write_text(main.lstrip(), encoding="utf-8")
    if lib:
        names.append("lib")
        (tmp_path / "lib.py").write_text(lib.lstrip(), encoding="utf-8")
    _run_both(tmp_path, names, threaded_pcc_runtime_archive, ("enum",))
