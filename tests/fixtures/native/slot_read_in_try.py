"""A mixin reads an attribute that only its subclasses may have."""
from collections import namedtuple


class Mixin(object):
    __slots__ = ()

    def read(self):
        try:
            return self._extra
        except AttributeError as error:
            return str(error)

    def copy(self):
        made = self._other(*(x.upper() for x in self))
        try:
            made._extra = self._extra
        except AttributeError:
            pass
        return made

    def nested(self):
        for _ in range(2):
            try:
                return [self._extra]
            except AttributeError:
                continue
            finally:
                self.seen.append("finally")
        return "never"


class Base(object):
    __slots__ = ()


class Pair(Base, namedtuple("Pair", "a b")):
    __slots__ = ("_extra",)


class Text(Pair, Mixin):
    __slots__ = ()
    seen = []


class Upper(Pair, Mixin):
    __slots__ = ()


Text._other = Upper
pair = Text("x", "y")
print(pair.read(), getattr(pair, "_extra", 5))
print(pair.copy(), pair.nested(), Text.seen)
pair._extra = 3
print(pair.read(), pair.copy()._extra, pair.nested(), len(Text.seen))
