"""pcc.stdlib.inspect — narrow runtime-friendly subset.

Module lookup, file and source queries follow CPython for modules,
functions, methods, classes, frames and code objects, without linecache,
import loaders or tokenize: getsourcelines/findsource read whole module
files only (a function or class source block raises NotImplementedError),
and files are read as UTF-8. Frames come from ``sys._getframe``.
"""
from __future__ import annotations

import os as _native_os
import sys as _native_sys
from collections import namedtuple
from enum import IntEnum
from keyword import iskeyword
from types import MappingProxyType, MethodType

# Code object flags, as in Include/cpython/code.h.
CO_OPTIMIZED = 0x0001
CO_NEWLOCALS = 0x0002
CO_VARARGS = 0x0004
CO_VARKEYWORDS = 0x0008
CO_NESTED = 0x0010
CO_GENERATOR = 0x0020
CO_NOFREE = 0x0040
CO_COROUTINE = 0x0080
CO_ITERABLE_COROUTINE = 0x0100
CO_ASYNC_GENERATOR = 0x0200
CO_HAS_DOCSTRING = 0x4000000
CO_METHOD = 0x8000000

class _empty:
    """Marker object for Signature.empty and Parameter.empty."""


class _ParameterKind(IntEnum):
    POSITIONAL_ONLY = 0
    POSITIONAL_OR_KEYWORD = 1
    VAR_POSITIONAL = 2
    KEYWORD_ONLY = 3
    VAR_KEYWORD = 4

    def __str__(self) -> str:
        return self.name

    @property
    def description(self) -> str:
        return _KIND_DESCRIPTIONS[int(self)]


_KIND_DESCRIPTIONS = (
    "positional-only",
    "positional or keyword",
    "variadic positional",
    "keyword-only",
    "variadic keyword",
)

_POSITIONAL_ONLY = _ParameterKind.POSITIONAL_ONLY
_POSITIONAL_OR_KEYWORD = _ParameterKind.POSITIONAL_OR_KEYWORD
_VAR_POSITIONAL = _ParameterKind.VAR_POSITIONAL
_KEYWORD_ONLY = _ParameterKind.KEYWORD_ONLY
_VAR_KEYWORD = _ParameterKind.VAR_KEYWORD


def formatannotation(annotation, base_module=None, *, quote_annotation_strings=True):
    """The text a signature shows for an annotation."""
    if isinstance(annotation, str):
        return repr(annotation) if quote_annotation_strings else annotation
    module = getattr(annotation, "__module__", None)
    if module == "typing":
        return repr(annotation).replace("typing.", "")
    if isinstance(annotation, type):
        if module == "builtins" or module == base_module:
            return annotation.__qualname__
        return module + "." + annotation.__qualname__
    return repr(annotation)


class Parameter:
    """One parameter of a Signature: name, kind, default and annotation."""

    __slots__ = ("_name", "_kind", "_default", "_annotation")

    POSITIONAL_ONLY = _POSITIONAL_ONLY
    POSITIONAL_OR_KEYWORD = _POSITIONAL_OR_KEYWORD
    VAR_POSITIONAL = _VAR_POSITIONAL
    KEYWORD_ONLY = _KEYWORD_ONLY
    VAR_KEYWORD = _VAR_KEYWORD
    empty = _empty

    def __init__(self, name, kind, *, default=_empty, annotation=_empty):
        try:
            kind = _ParameterKind(kind)
        except ValueError:
            raise ValueError("value " + repr(kind) + " is not a valid Parameter.kind") from None
        if default is not _empty and (kind is _VAR_POSITIONAL or kind is _VAR_KEYWORD):
            raise ValueError(kind.description + " parameters cannot have default values")
        if name is _empty:
            raise ValueError("name is a required attribute for Parameter")
        if not isinstance(name, str):
            raise TypeError("name must be a str, not a " + type(name).__name__)
        if iskeyword(name) and kind is not _POSITIONAL_ONLY:
            raise ValueError(repr(name) + " is not a valid parameter name")
        if not name.isidentifier():
            raise ValueError(repr(name) + " is not a valid parameter name")
        self._name = name
        self._kind = kind
        self._default = default
        self._annotation = annotation

    @property
    def name(self):
        return self._name

    @property
    def kind(self):
        return self._kind

    @property
    def default(self):
        return self._default

    @property
    def annotation(self):
        return self._annotation

    def replace(self, *, name=_empty, kind=_empty, annotation=_empty, default=_empty):
        """A copy with the given attributes changed."""
        return type(self)(
            self._name if name is _empty else name,
            self._kind if kind is _empty else kind,
            default=self._default if default is _empty else default,
            annotation=self._annotation if annotation is _empty else annotation,
        )

    def _format(self, quote_annotation_strings=True) -> str:
        text = self._name
        if self._annotation is not _empty:
            text += ": " + formatannotation(
                self._annotation, quote_annotation_strings=quote_annotation_strings)
        if self._default is not _empty:
            equals = "=" if self._annotation is _empty else " = "
            text += equals + repr(self._default)
        if self._kind is _VAR_POSITIONAL:
            return "*" + text
        if self._kind is _VAR_KEYWORD:
            return "**" + text
        return text

    def __str__(self) -> str:
        return self._format()

    def __repr__(self) -> str:
        return "<" + type(self).__name__ + ' "' + str(self) + '">'

    def __hash__(self) -> int:
        return hash((self._name, int(self._kind), self._annotation, self._default))

    def __eq__(self, other):
        if self is other:
            return True
        if not isinstance(other, Parameter):
            return NotImplemented
        return (self._name == other._name and self._kind is other._kind
                and self._default == other._default and self._annotation == other._annotation)


class BoundArguments:
    """What Signature.bind made of a call: ``arguments`` maps parameter names
    to values, ``args`` and ``kwargs`` are the call again."""

    __slots__ = ("arguments", "_signature")

    def __init__(self, signature, arguments):
        self.arguments = arguments
        self._signature = signature

    @property
    def signature(self):
        return self._signature

    def _split(self):
        args = []
        kwargs = {}
        by_keyword = False
        for name, parameter in self._signature.parameters.items():
            kind = parameter.kind
            if kind is _VAR_KEYWORD or kind is _KEYWORD_ONLY:
                by_keyword = True
            if name not in self.arguments:
                # A gap: whatever follows can only be named.
                if kind is not _VAR_POSITIONAL and kind is not _VAR_KEYWORD:
                    by_keyword = True
                continue
            value = self.arguments[name]
            if kind is _VAR_KEYWORD:
                kwargs.update(value)
            elif kind is _VAR_POSITIONAL:
                args.extend(value)
            elif by_keyword:
                kwargs[name] = value
            else:
                args.append(value)
        return tuple(args), kwargs

    @property
    def args(self):
        return self._split()[0]

    @property
    def kwargs(self):
        return self._split()[1]

    def apply_defaults(self) -> None:
        """Add the missing arguments that have a default; ``*args`` becomes
        () and ``**kwargs`` {}."""
        complete = {}
        for name, parameter in self._signature.parameters.items():
            if name in self.arguments:
                complete[name] = self.arguments[name]
            elif parameter.default is not _empty:
                complete[name] = parameter.default
            elif parameter.kind is _VAR_POSITIONAL:
                complete[name] = ()
            elif parameter.kind is _VAR_KEYWORD:
                complete[name] = {}
        self.arguments = complete

    def __eq__(self, other):
        if self is other:
            return True
        if not isinstance(other, BoundArguments):
            return NotImplemented
        return self._signature == other._signature and self.arguments == other.arguments

    __hash__ = None

    def __repr__(self) -> str:
        shown = []
        for name, value in self.arguments.items():
            shown.append(name + "=" + repr(value))
        return "<" + type(self).__name__ + " (" + ", ".join(shown) + ")>"


class Signature:
    """The parameters of a callable, in order, and its return annotation."""

    __slots__ = ("_parameters", "_return_annotation")

    empty = _empty

    def __init__(self, parameters=None, *, return_annotation=_empty, __validate_parameters__=True):
        by_name = {}
        latest = _POSITIONAL_ONLY
        seen_default = False
        for parameter in parameters or ():
            if __validate_parameters__:
                kind = parameter.kind
                name = parameter.name
                if kind < latest:
                    raise ValueError("wrong parameter order: " + latest.description
                                     + " parameter before " + kind.description + " parameter")
                latest = kind
                if kind is _POSITIONAL_ONLY or kind is _POSITIONAL_OR_KEYWORD:
                    if parameter.default is not _empty:
                        seen_default = True
                    elif seen_default:
                        raise ValueError("non-default argument follows default argument")
                if name in by_name:
                    raise ValueError("duplicate parameter name: " + repr(name))
            by_name[parameter.name] = parameter
        self._parameters = MappingProxyType(by_name)
        self._return_annotation = return_annotation

    @classmethod
    def from_callable(cls, obj, *, follow_wrapped=True, globals=None, locals=None, eval_str=False):
        return signature(obj, follow_wrapped=follow_wrapped, globals=globals, locals=locals, eval_str=eval_str)

    @property
    def parameters(self):
        return self._parameters

    @property
    def return_annotation(self):
        return self._return_annotation

    def replace(self, *, parameters=_empty, return_annotation=_empty):
        """A copy with the given attributes changed."""
        if parameters is _empty:
            parameters = self._parameters.values()
        if return_annotation is _empty:
            return_annotation = self._return_annotation
        return type(self)(parameters, return_annotation=return_annotation)

    def _bind(self, args, kwargs, partial):
        arguments = {}
        remaining = dict(kwargs)
        used = 0
        keyword_parameter = None
        named_positional_only = []
        in_order = True  # every parameter so far took a positional argument
        for name, parameter in self._parameters.items():
            kind = parameter.kind
            if kind is _VAR_KEYWORD:
                keyword_parameter = name
            elif kind is _VAR_POSITIONAL:
                in_order = False
                if used < len(args):
                    arguments[name] = tuple(args[used:])
                    used = len(args)
            elif kind is not _KEYWORD_ONLY and used < len(args):
                if kind is _POSITIONAL_OR_KEYWORD and name in remaining:
                    raise TypeError("multiple values for argument " + repr(name))
                arguments[name] = args[used]
                used += 1
            elif kind is not _POSITIONAL_ONLY and name in remaining:
                if used < len(args):
                    raise TypeError("too many positional arguments")
                arguments[name] = remaining.pop(name)
                in_order = False
            else:
                if kind is _POSITIONAL_ONLY and name in remaining:
                    named_positional_only.append(name)
                if parameter.default is _empty and not partial:
                    if used < len(args):
                        raise TypeError("too many positional arguments")
                    which = ""
                    if kind is _KEYWORD_ONLY and in_order:
                        which = "keyword-only "
                    elif kind is _POSITIONAL_ONLY and name in remaining:
                        which = "positional-only "
                    raise TypeError("missing a required " + which + "argument: " + repr(name))
                in_order = False
        if used < len(args):
            raise TypeError("too many positional arguments")
        if remaining:
            if keyword_parameter is not None:
                arguments[keyword_parameter] = remaining
            elif named_positional_only:
                raise TypeError("got some positional-only arguments passed as keyword arguments: "
                                + repr(", ".join(named_positional_only)))
            else:
                raise TypeError("got an unexpected keyword argument " + repr(next(iter(remaining))))
        return BoundArguments(self, arguments)

    def bind(self, /, *args, **kwargs):
        """The BoundArguments of a call; TypeError when it does not fit."""
        return self._bind(args, kwargs, False)

    def bind_partial(self, /, *args, **kwargs):
        """bind() that lets required arguments be missing."""
        return self._bind(args, kwargs, True)

    def format(self, *, max_width=None, quote_annotation_strings=True) -> str:
        shown = []
        slash_due = False
        star_due = True
        for parameter in self._parameters.values():
            text = parameter._format(quote_annotation_strings)
            kind = parameter.kind
            if kind is _POSITIONAL_ONLY:
                slash_due = True
            elif slash_due:
                shown.append("/")
                slash_due = False
            if kind is _VAR_POSITIONAL:
                star_due = False
            elif kind is _KEYWORD_ONLY and star_due:
                shown.append("*")
                star_due = False
            shown.append(text)
        if slash_due:
            shown.append("/")
        text = "(" + ", ".join(shown) + ")"
        if max_width is not None and len(text) > max_width:
            text = "(\n    " + ",\n    ".join(shown) + "\n)"
        if self._return_annotation is not _empty:
            text += " -> " + formatannotation(
                self._return_annotation, quote_annotation_strings=quote_annotation_strings)
        return text

    def __str__(self) -> str:
        return self.format()

    def __repr__(self) -> str:
        return "<" + type(self).__name__ + " " + str(self) + ">"

    def _comparable(self):
        # Keyword-only parameters are equal in any order.
        ordered = []
        by_keyword = {}
        for name, parameter in self._parameters.items():
            if parameter.kind is _KEYWORD_ONLY:
                by_keyword[name] = parameter
            else:
                ordered.append(parameter)
        return ordered, by_keyword

    def __eq__(self, other):
        if self is other:
            return True
        if not isinstance(other, Signature):
            return NotImplemented
        return (self._comparable() == other._comparable()
                and self._return_annotation == other._return_annotation)

    def __hash__(self) -> int:
        ordered, by_keyword = self._comparable()
        return hash((tuple(ordered), frozenset(by_keyword.values()), self._return_annotation))


class _SignatureText:
    """Reads the ``(a, /, b=1, *, c=None)`` text of a built-in callable."""

    def __init__(self, text, namespace):
        self.text = text
        self.at = 0
        self.namespace = namespace

    def next(self) -> str:
        while self.at < len(self.text) and self.text[self.at] in " \t\n":
            self.at += 1
        return self.text[self.at] if self.at < len(self.text) else ""

    def take(self, part) -> bool:
        self.next()
        if self.text.startswith(part, self.at):
            self.at += len(part)
            return True
        return False

    def expect(self, part) -> None:
        if not self.take(part):
            raise ValueError("expected " + part)

    def word(self) -> str:
        self.next()
        start = self.at
        while self.at < len(self.text) and (self.text[self.at] == "_" or self.text[self.at].isalnum()):
            self.at += 1
        word = self.text[start:self.at]
        if not word.isidentifier():
            raise ValueError("expected a name")
        return word

    def parameters(self):
        """The parameters, and whether the first one is the receiver."""
        out = []
        kind = _POSITIONAL_OR_KEYWORD
        receiver = False
        self.expect("(")
        while not self.take(")"):
            if self.take("/"):
                for index in range(len(out)):
                    out[index] = out[index].replace(kind=_POSITIONAL_ONLY)
            elif self.take("**"):
                out.append(Parameter(self.word(), _VAR_KEYWORD))
            elif self.take("*"):
                kind = _KEYWORD_ONLY
                if self.next() not in (",", ")"):
                    out.append(Parameter(self.word(), _VAR_POSITIONAL))
            else:
                if self.take("$"):
                    receiver = True
                name = self.word()
                default = self.value() if self.take("=") else _empty
                out.append(Parameter(name, kind, default=default))
            if self.next() != ")":
                self.expect(",")
        if self.next() != "":
            raise ValueError("text after the signature")
        return out, receiver

    def value(self):
        """A default: a literal, a name of the module, or these joined by
        ``+``, ``-`` and ``|``."""
        value = self.operand()
        while True:
            if self.take("+"):
                value = value + self.operand()
            elif self.take("-"):
                value = value - self.operand()
            elif self.take("|"):
                value = value | self.operand()
            else:
                return value

    def operand(self):
        first = self.next()
        if first == "-":
            self.at += 1
            return -self.operand()
        if first == "(":
            self.at += 1
            items, comma = self.items(")")
            return items[0] if len(items) == 1 and not comma else tuple(items)
        if first == "[":
            self.at += 1
            return self.items("]")[0]
        if first == "{":
            self.at += 1
            return self.braces()
        if first.isdigit() or first == ".":
            return self.number()
        start = self.at
        while self.at < len(self.text) and self.text[self.at] in "bBrRuU":
            self.at += 1
        if self.at < len(self.text) and self.text[self.at] in "'\"":
            return self.string(self.text[start:self.at].lower())
        self.at = start
        return self.name()

    def items(self, end):
        out = []
        comma = False
        while not self.take(end):
            out.append(self.value())
            comma = self.take(",")
            if not comma:
                self.expect(end)
                break
        return out, comma

    def braces(self):
        if self.take("}"):
            return {}
        key = self.value()
        if not self.take(":"):
            out = {key}
            while self.take(","):
                if self.next() == "}":
                    break
                out.add(self.value())
            self.expect("}")
            return out
        table = {key: self.value()}
        while self.take(","):
            if self.next() == "}":
                break
            key = self.value()
            self.expect(":")
            table[key] = self.value()
        self.expect("}")
        return table

    def number(self):
        start = self.at
        text = self.text
        while self.at < len(text):
            char = text[self.at]
            if char in "+-" and text[self.at - 1] in "eE" and text[start:start + 2].lower() != "0x":
                self.at += 1
            elif char.isalnum() or char in "._":
                self.at += 1
            else:
                break
        token = text[start:self.at]
        if token[-1] in "jJ":
            return complex(token)
        try:
            return int(token, 0)
        except ValueError:
            return float(token)

    def string(self, prefix):
        quote = self.text[self.at]
        self.at += 1
        out = []
        while True:
            if self.at >= len(self.text):
                raise ValueError("unterminated string")
            char = self.text[self.at]
            self.at += 1
            if char == quote:
                break
            if char == "\\":
                if "r" in prefix:
                    out.append(char)
                    char = self.text[self.at]
                    self.at += 1
                else:
                    char = self.escape()
            out.append(char)
        value = "".join(out)
        return value.encode("latin-1") if "b" in prefix else value

    def escape(self) -> str:
        char = self.text[self.at]
        self.at += 1
        if char in _ESCAPES:
            return _ESCAPES[char]
        if char in _ESCAPE_DIGITS:
            digits = self.text[self.at:self.at + _ESCAPE_DIGITS[char]]
            self.at += len(digits)
            return chr(int(digits, 16))
        if char in "01234567":
            start = self.at - 1
            while self.at < start + 3 and self.text[self.at] in "01234567":
                self.at += 1
            return chr(int(self.text[start:self.at], 8))
        return "\\" + char

    def name(self):
        word = self.word()
        if word in _CONSTANTS:
            return _CONSTANTS[word]
        dotted = word
        while self.take("."):
            dotted += "." + self.word()
        for namespace in (self.namespace, _native_sys.modules):
            value = _dotted_value(namespace, dotted)
            if value is not _empty:
                break
        if value is None or isinstance(value, (str, int, float, bytes, bool)):
            return value
        raise ValueError("no constant called " + dotted)


_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", "'": "'", '"': '"',
            "a": "\a", "b": "\b", "f": "\f", "v": "\v", "\n": ""}
_ESCAPE_DIGITS = {"x": 2, "u": 4, "U": 8}
_CONSTANTS = {"None": None, "True": True, "False": False}


def _dotted_value(namespace, dotted):
    """``a.b.c`` looked up from a namespace whose keys may hold dots."""
    parts = dotted.split(".")
    for count in range(len(parts), 0, -1):
        value = namespace.get(".".join(parts[:count]), _empty)
        if value is not _empty:
            for part in parts[count:]:
                value = getattr(value, part, _empty)
            return value
    return _empty


def _signature_from_text(obj, text, skip_bound_argument):
    module = _native_sys.modules.get(getattr(obj, "__module__", None) or "")
    try:
        parameters, receiver = _SignatureText(text, getattr(module, "__dict__", {})).parameters()
    except (ValueError, TypeError, IndexError):
        raise ValueError(repr(obj) + " builtin has invalid signature") from None
    if receiver:
        # A module function never shows its module, nor a bound one its
        # receiver.
        owner = getattr(obj, "__self__", None)
        if owner is not None and (ismodule(owner) or skip_bound_argument):
            parameters.pop(0)
        else:
            parameters[0] = parameters[0].replace(kind=_POSITIONAL_ONLY)
    return Signature(parameters)


def _signature_from_function(func):
    code = func.__code__
    names = code.co_varnames
    positional = code.co_argcount
    keyword_only = code.co_kwonlyargcount
    defaults = func.__defaults__ or ()
    keyword_defaults = func.__kwdefaults__ or {}
    annotations = func.__annotations__ or {}
    parameters = []
    first_default = positional - len(defaults)
    for index in range(positional):
        name = names[index]
        parameters.append(Parameter(
            name,
            _POSITIONAL_ONLY if index < code.co_posonlyargcount else _POSITIONAL_OR_KEYWORD,
            default=defaults[index - first_default] if index >= first_default else _empty,
            annotation=annotations.get(name, _empty),
        ))
    at = positional + keyword_only
    if code.co_flags & CO_VARARGS:
        name = names[at]
        parameters.append(Parameter(name, _VAR_POSITIONAL, annotation=annotations.get(name, _empty)))
        at += 1
    for name in names[positional:positional + keyword_only]:
        parameters.append(Parameter(
            name, _KEYWORD_ONLY,
            default=keyword_defaults.get(name, _empty), annotation=annotations.get(name, _empty),
        ))
    if code.co_flags & CO_VARKEYWORDS:
        name = names[at]
        parameters.append(Parameter(name, _VAR_KEYWORD, annotation=annotations.get(name, _empty)))
    return Signature(parameters, return_annotation=annotations.get("return", _empty))


def _is_like_function(obj) -> bool:
    """A callable that carries a function's attributes, such as Cython's."""
    if isclass(obj) or not hasattr(getattr(obj, "__code__", None), "co_varnames"):
        return False
    return hasattr(obj, "__defaults__") and hasattr(obj, "__kwdefaults__")


_BUILTIN_CALLABLE_TYPES = (
    "builtin_function_or_method", "method_descriptor", "classmethod_descriptor",
    "wrapper_descriptor", "method-wrapper",
)


def _is_builtin_callable(obj) -> bool:
    kind = type(obj)
    return isinstance(obj, _BuiltinFunctionType) or (
        kind.__name__ in _BUILTIN_CALLABLE_TYPES and kind.__module__ == "builtins")


def _without_first(signature):
    """The signature left when the receiver fills the first parameter."""
    parameters = list(signature.parameters.values())
    if not parameters or parameters[0].kind is _VAR_KEYWORD or parameters[0].kind is _KEYWORD_ONLY:
        raise ValueError("invalid method signature")
    if parameters[0].kind is not _VAR_POSITIONAL:
        parameters.pop(0)
    return signature.replace(parameters=parameters)


def _signature_of_partial(partial, signature):
    """What is left to pass to ``partial``: positional arguments it holds are
    gone, and from the first one it holds by keyword on all are keyword-only."""
    try:
        held = signature.bind_partial(*partial.args, **partial.keywords).arguments
    except TypeError as error:
        raise ValueError("partial object " + repr(partial) + " has incorrect arguments") from error
    parameters = []
    keyword_only = False
    for name, parameter in signature.parameters.items():
        kind = parameter.kind
        if name in held and kind is not _VAR_POSITIONAL and kind is not _VAR_KEYWORD:
            if name not in partial.keywords or kind is _POSITIONAL_ONLY:
                continue
            keyword_only = True
            parameter = parameter.replace(default=held[name])
        if keyword_only:
            if kind is _VAR_POSITIONAL:
                continue
            if kind is _POSITIONAL_OR_KEYWORD:
                parameter = parameter.replace(kind=_KEYWORD_ONLY)
        parameters.append(parameter)
    return signature.replace(parameters=parameters)


def _python_method(cls, name):
    """The function that defines special method ``name`` of ``cls``, or None
    when the class has it from a built-in type."""
    for base in cls.__mro__:
        namespace = base.__dict__
        if name in namespace:
            if base.__module__ == "builtins":
                return None
            method = namespace[name]
            if isinstance(method, (staticmethod, classmethod)):
                method = method.__func__
            return None if _is_builtin_callable(method) else method
    return None


def _signature_of_dataclass(cls, method):
    """The signature from the fields of a compiled dataclass, whose
    ``__init__`` holds no annotations; None when it wrote its own."""
    from dataclasses import MISSING, _HAS_DEFAULT_FACTORY, _init_fields
    accepted = _init_fields(cls)
    code = getattr(method, "__code__", None)
    if accepted is None or code is None or method.__annotations__:
        return None
    names = code.co_varnames[1:code.co_argcount + code.co_kwonlyargcount]
    if list(names) != [item.name for item in accepted]:
        return None
    parameters = []
    for item in accepted:
        default = item.default
        if item.default_factory is not MISSING:
            default = _HAS_DEFAULT_FACTORY
        parameters.append(Parameter(
            item.name, _KEYWORD_ONLY if item.kw_only else _POSITIONAL_OR_KEYWORD,
            default=_empty if default is MISSING else default,
            annotation=getattr(item, "type", _empty),
        ))
    return Signature(parameters, return_annotation=None)


def _signature_of_class(cls):
    call = _python_method(type(cls), "__call__")
    if call is not None:
        return _without_first(_signature_of(call))
    methods = {"__new__": _python_method(cls, "__new__"), "__init__": _python_method(cls, "__init__")}
    for base in cls.__mro__:
        for name, method in methods.items():
            if method is not None and name in base.__dict__:
                if name == "__init__" and getattr(base, "__pcc_dataclass_fields__", None) is not None:
                    generated = _signature_of_dataclass(base, method)
                    if generated is not None:
                        return generated
                return _without_first(_signature_of(method))
    for base in cls.__mro__:
        if base is not object:
            text = getattr(base, "__text_signature__", None)
            if text:
                return _signature_from_text(base, text, True)
    if type not in cls.__mro__ and not _has_builtin_constructor(cls):
        return Signature()
    if type in cls.__mro__:
        raise ValueError("callable " + repr(cls) + " is not supported by signature")
    raise ValueError("no signature found for builtin type " + repr(cls))


def _has_builtin_constructor(cls) -> bool:
    """Whether a built-in type below object supplies __new__ or __init__."""
    for base in cls.__mro__:
        if base is object:
            return False
        namespace = base.__dict__
        if "__new__" in namespace or "__init__" in namespace:
            return True
    return False


def _signature_of(obj, follow_wrapped=True, skip_bound_argument=True):
    if not callable(obj):
        raise TypeError(repr(obj) + " is not a callable object")
    if ismethod(obj):
        whole = _signature_of(obj.__func__, follow_wrapped, skip_bound_argument)
        return _without_first(whole) if skip_bound_argument else whole
    if follow_wrapped:
        obj = unwrap(obj, stop=_ends_unwrapping)
        if ismethod(obj):
            return _signature_of(obj, follow_wrapped, skip_bound_argument)
    own = getattr(obj, "__signature__", None)
    if own is not None:
        if not isinstance(own, (Signature, str)) and callable(own):
            own = own()
        if isinstance(own, str):
            return _signature_from_text(obj, own, skip_bound_argument)
        if not isinstance(own, Signature):
            raise TypeError("unexpected object " + repr(own) + " in __signature__ attribute")
        return own
    if _is_builtin_callable(obj):
        text = getattr(obj, "__text_signature__", None)
        if not text:
            raise ValueError("no signature found for builtin " + repr(obj))
        return _signature_from_text(obj, text, skip_bound_argument)
    if isfunction(obj) or _is_like_function(obj):
        if not hasattr(obj, "__code__"):
            raise ValueError("no signature found for " + repr(obj))
        return _signature_from_function(obj)
    functools = _native_sys.modules.get("functools")
    if functools is not None and isinstance(obj, functools.partial):
        return _signature_of_partial(obj, _signature_of(obj.func, follow_wrapped, skip_bound_argument))
    if isclass(obj):
        return _signature_of_class(obj)
    call = _python_method(type(obj), "__call__")
    if call is not None:
        return _without_first(_signature_of(call, follow_wrapped, skip_bound_argument))
    call = getattr(type(obj), "__call__", None)
    if call is not None and _is_builtin_callable(call):
        text = getattr(call, "__text_signature__", None)
        if text:
            return _without_first(_signature_from_text(call, text, skip_bound_argument))
    raise ValueError("callable " + repr(obj) + " is not supported by signature")


def _ends_unwrapping(func) -> bool:
    return hasattr(func, "__signature__") or ismethod(func)


def signature(obj, *, follow_wrapped=True, globals=None, locals=None, eval_str=False):
    """The Signature of a callable. A function answers from its definition, a
    built-in one from ``__text_signature__``; ValueError when it has none.

    An annotation is shown when the function carries it, which in a compiled
    program a decorated module-level function does."""
    if eval_str:
        raise NotImplementedError("pcc inspect does not evaluate annotation strings")
    return _signature_of(obj, follow_wrapped)


FullArgSpec = namedtuple(
    "FullArgSpec", "args, varargs, varkw, defaults, kwonlyargs, kwonlydefaults, annotations")


def getfullargspec(func):
    """The names and defaults of a callable's parameters, the receiver of a
    bound method included."""
    try:
        found = _signature_of(func, False, False)
    except Exception as error:
        raise TypeError("unsupported callable") from error
    args = []
    varargs = None
    varkw = None
    defaults = []
    keyword_only = []
    keyword_defaults = {}
    annotations = {}
    for name, parameter in found.parameters.items():
        kind = parameter.kind
        if kind is _VAR_POSITIONAL:
            varargs = name
        elif kind is _VAR_KEYWORD:
            varkw = name
        elif kind is _KEYWORD_ONLY:
            keyword_only.append(name)
            if parameter.default is not _empty:
                keyword_defaults[name] = parameter.default
        else:
            args.append(name)
            if parameter.default is not _empty:
                defaults.append(parameter.default)
        if parameter.annotation is not _empty:
            annotations[name] = parameter.annotation
    if found.return_annotation is not _empty:
        annotations["return"] = found.return_annotation
    return FullArgSpec(args, varargs, varkw, tuple(defaults) or None, keyword_only,
                       keyword_defaults or None, annotations)


# types.FunctionType: a def or lambda, not a builtin, as CPython's
# isfunction checks.
_FunctionType = type(lambda: None)
_BuiltinFunctionType = type(len)


def isfunction(obj):
    return isinstance(obj, _FunctionType)


def isbuiltin(obj):
    return isinstance(obj, _BuiltinFunctionType)


def getmro(cls):
    """Return the class's method resolution order, including the class itself."""
    return cls.__mro__


def ismethod(obj):
    return isinstance(obj, MethodType)


def isclass(obj):
    return isinstance(obj, type)


def ismodule(obj):
    return type(obj).__name__ == "module"


def isframe(obj):
    return type(obj).__name__ == "frame"


def iscode(obj):
    return type(obj).__name__ == "code"


def istraceback(obj):
    return type(obj).__name__ == "traceback"


def ismethoddescriptor(obj):
    """Whether ``obj`` binds like a method (``str.split``) without being a
    function, a method, a class or a data descriptor."""
    if isclass(obj) or ismethod(obj) or isfunction(obj):
        return False
    kind = type(obj)
    return hasattr(kind, "__get__") and not hasattr(kind, "__set__") and not hasattr(kind, "__delete__")


def isroutine(obj):
    return isbuiltin(obj) or isfunction(obj) or ismethod(obj) or ismethoddescriptor(obj)


def _wrapped_function(obj):
    """The function a bound method or a functools.partial calls."""
    while ismethod(obj):
        obj = obj.__func__
    functools = _native_sys.modules.get("functools")
    while functools is not None and isinstance(obj, functools.partial):
        obj = obj.func
    return obj


def _has_code_flag(obj, flag) -> bool:
    obj = _wrapped_function(obj)
    if not (isfunction(obj) or _is_like_function(obj)):
        return False
    return bool(obj.__code__.co_flags & flag)


def isgeneratorfunction(obj):
    """Whether ``obj`` is a ``def`` with a ``yield`` in its body."""
    return _has_code_flag(obj, CO_GENERATOR)


# What markcoroutinefunction leaves on a function.
_is_coroutine_mark = object()


def markcoroutinefunction(func):
    """Make iscoroutinefunction(func) true for a callable that returns an
    awaitable without being an ``async def``."""
    if hasattr(func, "__func__"):
        func = func.__func__
    func._is_coroutine_marker = _is_coroutine_mark
    return func


def iscoroutinefunction(obj):
    """Whether ``obj`` is an ``async def`` without a ``yield``, or marked."""
    if _has_code_flag(obj, CO_COROUTINE):
        return True
    return getattr(_wrapped_function(obj), "_is_coroutine_marker", None) is _is_coroutine_mark


def isasyncgenfunction(obj):
    """Whether ``obj`` is an ``async def`` with a ``yield`` in its body."""
    return _has_code_flag(obj, CO_ASYNC_GENERATOR)


def isawaitable(obj):
    return hasattr(obj, "__await__")


def getmodule(obj, _filename=None):
    """The module ``obj`` was defined in: a module is its own, anything
    else names its module in ``__module__``. CPython's search of loaded
    modules by file name is not done; such objects give None."""
    if ismodule(obj):
        return obj
    module_name = getattr(obj, "__module__", None)
    if module_name is not None:
        return _native_sys.modules.get(module_name)
    return None


def getfile(obj):
    """The file ``obj`` was defined in."""
    if ismodule(obj):
        filename = getattr(obj, "__file__", None)
        if filename:
            return filename
        raise TypeError(repr(obj) + " is a built-in module")
    if isclass(obj):
        if hasattr(obj, "__module__"):
            module = _native_sys.modules.get(obj.__module__)
            filename = getattr(module, "__file__", None)
            if filename:
                return filename
            if obj.__module__ == "__main__":
                raise OSError("source code not available")
        raise TypeError(repr(obj) + " is a built-in class")
    if hasattr(obj, "__func__"):
        obj = obj.__func__
    if hasattr(obj, "__code__"):
        obj = obj.__code__
    if istraceback(obj):
        obj = obj.tb_frame
    if isframe(obj):
        obj = obj.f_code
    if iscode(obj) or hasattr(obj, "co_filename"):
        return obj.co_filename
    raise TypeError(
        "module, class, method, function, traceback, frame, or code object "
        "was expected, got " + type(obj).__name__
    )


_BYTECODE_SUFFIXES = (".pyc",)
_EXTENSION_SUFFIXES = (".so", ".pyd", ".dylib")


def getsourcefile(obj):
    """The source file of ``obj`` if it exists, else None."""
    filename = getfile(obj)
    for suffix in _BYTECODE_SUFFIXES:
        if filename.endswith(suffix):
            filename = filename[:len(filename) - len(suffix)] + ".py"
            break
    else:
        for suffix in _EXTENSION_SUFFIXES:
            if filename.endswith(suffix):
                return None
    if _native_os.path.exists(filename):
        return filename
    return None


def _source_lines(filename):
    """The lines of ``filename`` with their ends, the last one ended, as
    linecache gives them; [] when it cannot be read."""
    try:
        with open(filename, "r", encoding="utf-8") as handle:
            lines = handle.readlines()
    except (OSError, UnicodeDecodeError):
        return []
    if lines and not lines[-1].endswith("\n"):
        lines[-1] = lines[-1] + "\n"
    return lines


def _is_module_source(obj):
    if istraceback(obj):
        obj = obj.tb_frame
    return ismodule(obj) or (isframe(obj) and obj.f_code.co_name == "<module>")


def findsource(obj):
    """The lines of the file ``obj`` was defined in and the index of its
    first line, for a module (or a module body's frame)."""
    filename = getsourcefile(obj)
    if not filename:
        filename = getfile(obj)
        if not (filename.startswith("<") and filename.endswith(">")):
            raise OSError("source code not available")
    lines = _source_lines(filename)
    if not lines:
        raise OSError("could not get source code")
    if _is_module_source(obj):
        return lines, 0
    raise NotImplementedError(
        "pcc inspect reads whole module sources only; the source block of "
        + type(obj).__name__ + " objects needs tokenize"
    )


def getsourcelines(obj):
    obj = unwrap(obj)
    lines, lnum = findsource(obj)
    return lines, lnum


def getsource(obj):
    lines, _lnum = getsourcelines(obj)
    return "".join(lines)


def getmembers(obj, predicate=None):
    out = []
    for name in dir(obj):
        try:
            value = getattr(obj, name)
        except Exception:
            continue
        if predicate is None or predicate(value):
            out.append((name, value))
    out.sort(key=lambda x: x[0])
    return out


def getattr_static(obj, attr, default=_empty):
    try:
        return getattr(obj, attr)
    except AttributeError:
        if default is not _empty:
            return default
        raise


def cleandoc(doc):
    """Remove the common margin after the first line (PEP 257)."""
    lines = doc.expandtabs().split("\n")
    margin = -1
    for index in range(1, len(lines)):
        line = lines[index]
        body = line.lstrip(" ")
        if body:
            width = len(line) - len(body)
            if margin < 0 or width < margin:
                margin = width
    lines[0] = lines[0].lstrip(" ")
    if margin > 0:
        for index in range(1, len(lines)):
            lines[index] = lines[index][margin:]
    # A space-only line can still carry indentation after the common
    # margin is removed. Discard only genuinely empty boundary lines.
    first = 0
    end = len(lines)
    while first < end and not lines[first]:
        first += 1
    while end > first and not lines[end - 1]:
        end -= 1
    return "\n".join(lines[first:end])


def getdoc(obj):
    doc = getattr(obj, "__doc__", None)
    return cleandoc(doc) if isinstance(doc, str) else None


def unwrap(func, *, stop=None):
    seen = set()
    while hasattr(func, "__wrapped__"):
        if stop is not None and stop(func):
            break
        if id(func) in seen:
            break
        seen.add(id(func))
        func = func.__wrapped__
    return func


def currentframe():
    """The caller's frame."""
    return _native_sys._getframe(1)


def stack(context=1):
    return []
