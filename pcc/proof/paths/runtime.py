"""The names that files of the path theory import.

Such a file is Python syntax with a meaning of its own: ``Path[A, x, y]`` holds
functions on a line from ``x`` to ``y``, and boxes and glued types compute by
the rules in ``values``. The checker computes with it. Python can import the file
and run the functions on plain data; what uses boxes and glued types it cannot.
"""

from __future__ import annotations


class _Form:
    def __init__(self, name):
        self.name = name

    def __getitem__(self, item):
        return self

    def __call__(self, *args):
        raise TypeError(f"{self.name} belongs to the path theory and is computed by its checker")


class Data:
    """The base of types that are given by their constructors."""

    __match_args__ = ()

    def __init_subclass__(cls):
        super().__init_subclass__()
        cls.__match_args__ = tuple(cls.__annotations__)

    def __init__(self, *args):
        if len(args) != len(self.__match_args__):
            raise TypeError(f"{type(self).__name__} is an element with {len(self.__match_args__)} fields")
        for name, value in zip(self.__match_args__, args):
            setattr(self, name, value)

    def __eq__(self, other):
        return type(self) is type(other) and vars(self) == vars(other)

    def __hash__(self):
        return hash((type(self), *vars(self).values()))

    def __repr__(self):
        return f"{type(self).__name__}({', '.join(map(repr, vars(self).values()))})"


Type = _Form("Type")
Fn = _Form("Fn")
Pi = _Form("Pi")
Sigma = _Form("Sigma")
Path = _Form("Path")
PathOver = _Form("PathOver")
Glue = _Form("Glue")
comp = _Form("comp")
fill = _Form("fill")
glue = _Form("glue")
transport = _Form("transport")
unglue = _Form("unglue")
