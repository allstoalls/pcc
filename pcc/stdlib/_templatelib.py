"""The objects that a template string makes, which CPython writes in C
(Objects/templateobject.c and interpolationobject.c).

``t"..."`` compiles to a call of ``_template``. string/templatelib.py names
the classes for programs.
"""
from __future__ import annotations

import _pcc_type_alias as _alias


def _refuse_store(self, name):
    if name in type(self).__slots__ or name == "values":
        raise AttributeError("readonly attribute")
    raise AttributeError("'string.templatelib." + type(self).__name__ + "' object has no attribute '" + name
                         + "' and no __dict__ for setting new attributes")


def _final(cls):
    raise TypeError("type 'string.templatelib." + cls.__mro__[1].__name__ + "' is not an acceptable base type")


class Interpolation:
    """Interpolation object"""

    __module__ = "string.templatelib"
    __slots__ = ("value", "expression", "conversion", "format_spec")
    __match_args__ = ("value", "expression", "conversion", "format_spec")

    def __init__(self, value, expression="", conversion=None, format_spec=""):
        for name, text in (("expression", expression), ("format_spec", format_spec)):
            if not isinstance(text, str):
                raise TypeError("Interpolation() argument '" + name + "' must be str, not "
                                + ("None" if text is None else type(text).__name__))
        if conversion is not None:
            if not isinstance(conversion, str):
                raise TypeError("Interpolation() argument 'conversion' must be str, not " + type(conversion).__name__)
            if conversion not in ("s", "a", "r"):
                raise ValueError("Interpolation() argument 'conversion' must be one of 's', 'a' or 'r'")
        object.__setattr__(self, "value", value)
        object.__setattr__(self, "expression", expression)
        object.__setattr__(self, "conversion", conversion)
        object.__setattr__(self, "format_spec", format_spec)

    def __setattr__(self, name, value):
        _refuse_store(self, name)

    def __delattr__(self, name):
        _refuse_store(self, name)

    def __init_subclass__(cls, **kwargs):
        _final(cls)

    def __class_getitem__(cls, item, /):
        return _alias.GenericAlias(cls, item)

    def __repr__(self):
        return (f"Interpolation({self.value!r}, {self.expression!r}, {self.conversion!r}, "
                f"{self.format_spec!r})")

    def __reduce__(self):
        return Interpolation, (self.value, self.expression, self.conversion, self.format_spec)


class TemplateIter:
    __module__ = "string.templatelib"
    __slots__ = ("_parts",)

    def __init__(self, template):
        parts = []
        strings = template.strings
        interpolations = template.interpolations
        for index in range(len(strings)):
            if strings[index]:
                parts.append(strings[index])
            if index < len(interpolations):
                parts.append(interpolations[index])
        self._parts = iter(parts)

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._parts)

    def __reduce__(self):
        raise TypeError("cannot pickle 'TemplateIter' object")


class Template:
    """Template object"""

    __module__ = "string.templatelib"
    __slots__ = ("strings", "interpolations")

    def __init__(self, *args, **kwargs):
        if kwargs:
            raise TypeError("Template.__new__ only accepts *args arguments")
        strings = []
        interpolations = []
        text = ""
        for part in args:
            if isinstance(part, str):
                text = text + part
            elif isinstance(part, Interpolation):
                strings.append(text)
                interpolations.append(part)
                text = ""
            else:
                raise TypeError("Template.__new__ *args need to be of type 'str' or 'Interpolation', got "
                                + type(part).__name__)
        strings.append(text)
        object.__setattr__(self, "strings", tuple(strings))
        object.__setattr__(self, "interpolations", tuple(interpolations))

    @property
    def values(self):
        """Values of interpolations"""
        return tuple([part.value for part in self.interpolations])

    def __setattr__(self, name, value):
        _refuse_store(self, name)

    def __delattr__(self, name):
        _refuse_store(self, name)

    def __init_subclass__(cls, **kwargs):
        _final(cls)

    def __class_getitem__(cls, item, /):
        return _alias.GenericAlias(cls, item)

    def __iter__(self):
        return TemplateIter(self)

    def __add__(self, other):
        if not isinstance(other, Template):
            raise TypeError("can only concatenate string.templatelib.Template (not \"" + type(other).__name__
                            + "\") to string.templatelib.Template")
        return _template(self.strings[:-1] + (self.strings[-1] + other.strings[0],) + other.strings[1:],
                         self.interpolations + other.interpolations)

    def __repr__(self):
        return f"Template(strings={self.strings!r}, interpolations={self.interpolations!r})"

    def __reduce__(self):
        from string.templatelib import _template_unpickle

        return _template_unpickle, (self.strings, self.interpolations)


def _interpolation(value, expression, conversion, format_spec):
    """The Interpolation of a literal, whose parts need no check."""
    made = object.__new__(Interpolation)
    object.__setattr__(made, "value", value)
    object.__setattr__(made, "expression", expression)
    object.__setattr__(made, "conversion", conversion)
    object.__setattr__(made, "format_spec", format_spec)
    return made


def _template(strings, interpolations):
    """The Template of a literal: one more string than interpolations."""
    made = object.__new__(Template)
    object.__setattr__(made, "strings", strings)
    object.__setattr__(made, "interpolations", interpolations)
    return made
