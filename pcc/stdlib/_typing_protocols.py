"""typing's protocol classes, as run-time values."""

from _typing import Generic, Protocol, TypeVar
from _typing_forms import AnyStr


def _protocol(cls):
    cls.__module__ = "typing"
    cls._is_runtime_protocol = True
    return cls


class SupportsInt(Protocol):
    """An ABC with one abstract method __int__."""

    def __int__(self):
        pass


class SupportsFloat(Protocol):
    """An ABC with one abstract method __float__."""

    def __float__(self):
        pass


class SupportsComplex(Protocol):
    """An ABC with one abstract method __complex__."""

    def __complex__(self):
        pass


class SupportsBytes(Protocol):
    """An ABC with one abstract method __bytes__."""

    def __bytes__(self):
        pass


class SupportsIndex(Protocol):
    """An ABC with one abstract method __index__."""

    def __index__(self):
        pass


T_co = TypeVar("T_co", covariant=True)


class SupportsAbs(Protocol[T_co]):
    """An ABC with one abstract method __abs__ that is covariant in its
    return type."""

    def __abs__(self):
        pass


class SupportsRound(Protocol[T_co]):
    """An ABC with one abstract method __round__ that is covariant in its
    return type."""

    def __round__(self, ndigits=0):
        pass


for _class in (SupportsInt, SupportsFloat, SupportsComplex, SupportsBytes, SupportsIndex, SupportsAbs,
               SupportsRound):
    _protocol(_class)


class IO(Generic[AnyStr]):
    """Generic base class for TextIO and BinaryIO."""


class BinaryIO(IO[bytes]):
    """Typed version of the return of open() in binary mode."""


class TextIO(IO[str]):
    """Typed version of the return of open() in text mode."""


for _class in (IO, BinaryIO, TextIO):
    _class.__module__ = "typing"
