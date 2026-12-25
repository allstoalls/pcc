# Taken from CPython 3.15.3, Lib/annotationlib.py, with these changes:
# * ForwardRef is the class of _typing, which makes them for typing's own
#   strings; what it does with its text is _evaluate and the functions here;
# * a _Stringifier holds the text of its expression and how tightly that
#   binds (_Text), not an ast node, so the module does not link ast;
# * a compiled __annotate__ cannot run with other globals. The compiler gives
#   it a second body that takes the values of its names from the object
#   passed as the format (_FakeGlobals; function_annotations.py). A function
#   that a program writes itself has no such body: it is called with
#   VALUE_WITH_FAKE_GLOBALS and its values are taken as they are;
# * builtins is imported where a text is evaluated: a program that names
#   nothing that does so links neither it nor the evaluator
#   (pipeline_dependency_closure).
"""Helpers for introspecting and wrapping annotations."""

import _typing
import enum
import keyword
import sys
import types

# The module is the same in every program (docs/compiler-cache-retention.md).
__pcc_enum_classes__ = True

__all__ = [
    "Format",
    "ForwardRef",
    "call_annotate_function",
    "call_evaluate_function",
    "get_annotate_from_class_namespace",
    "get_annotations",
    "annotations_to_string",
    "type_repr",
]


class Format(enum.IntEnum):
    VALUE = 1
    VALUE_WITH_FAKE_GLOBALS = 2
    FORWARDREF = 3
    STRING = 4


_sentinel = object()
# Following `NAME_ERROR_MSG` in `ceval_macros.h`:
_NAME_ERROR_MSG = "name '{name:.200}' is not defined"


ForwardRef = _typing.ForwardRef


def _evaluate(
    self,
    *,
    globals=None,
    locals=None,
    type_params=None,
    owner=None,
    format=Format.VALUE,
):
    """Evaluate the forward reference and return the value.

    If the forward reference cannot be evaluated, raise an exception.
    """
    import builtins

    match format:
        case Format.STRING:
            return self.__resolved_str__
        case Format.VALUE:
            is_forwardref_format = False
        case Format.FORWARDREF:
            is_forwardref_format = True
        case _:
            raise NotImplementedError(format)
    if isinstance(self.__cell__, types.CellType):
        try:
            return self.__cell__.cell_contents
        except ValueError:
            pass
    if owner is None:
        owner = self.__owner__

    if globals is None and self.__forward_module__ is not None:
        globals = getattr(
            sys.modules.get(self.__forward_module__, None), "__dict__", None
        )
    if globals is None:
        globals = self.__globals__
    if globals is None:
        if isinstance(owner, type):
            module_name = getattr(owner, "__module__", None)
            if module_name:
                module = sys.modules.get(module_name, None)
                if module:
                    globals = getattr(module, "__dict__", None)
        elif isinstance(owner, types.ModuleType):
            globals = getattr(owner, "__dict__", None)
        elif callable(owner):
            globals = getattr(owner, "__globals__", None)

    # If we pass None to eval() below, the globals of this module are used.
    if globals is None:
        globals = {}

    if type_params is None and owner is not None:
        type_params = getattr(owner, "__type_params__", None)

    if locals is None:
        locals = {}
        if isinstance(owner, type):
            locals.update(vars(owner))
    elif (
        type_params is not None
        or isinstance(self.__cell__, dict)
        or self.__extra_names__
    ):
        # Create a new locals dict if necessary,
        # to avoid mutating the argument.
        locals = dict(locals)

    # "Inject" type parameters into the local namespace
    # (unless they are shadowed by assignments *in* the local namespace),
    # as a way of emulating annotation scopes when calling `eval()`
    if type_params is not None:
        for param in type_params:
            locals.setdefault(param.__name__, param)

    # Similar logic can be used for nonlocals, which should not
    # override locals.
    if isinstance(self.__cell__, dict):
        for cell_name, cell in self.__cell__.items():
            try:
                cell_value = cell.cell_contents
            except ValueError:
                pass
            else:
                locals.setdefault(cell_name, cell_value)

    if self.__extra_names__:
        locals.update(self.__extra_names__)

    arg = self.__forward_arg__
    if arg.isidentifier() and not keyword.iskeyword(arg):
        resolved = _sentinel
        if arg in locals:
            resolved = locals[arg]
        elif arg in globals:
            resolved = globals[arg]
        elif hasattr(builtins, arg):
            resolved = getattr(builtins, arg)

        if resolved is not _sentinel:
            if isinstance(resolved, types.LazyImportType):
                # We try reifying the lazy object. If this fails, we propagate
                # the error in the VALUE format and leave the
                # ForwardRef unresolved in the FORWARDREF format.
                try:
                    return resolved.resolve()
                except Exception:
                    if not is_forwardref_format:
                        raise
                    return self
            else:
                return resolved
        elif is_forwardref_format:
            return self
        else:
            raise NameError(_NAME_ERROR_MSG.format(name=arg), name=arg)
    else:
        code = self.__forward_code__
        try:
            return eval(code, globals=globals, locals=locals)
        except Exception:
            if not is_forwardref_format:
                raise

        # All variables, in scoping order, should be checked before
        # triggering __missing__ to create a _Stringifier.
        new_locals = _StringifierDict(
            {**builtins.__dict__, **globals, **locals},
            globals=globals,
            owner=owner,
            is_class=self.__forward_is_class__,
            format=format,
        )
        try:
            result = eval(code, globals=globals, locals=new_locals)
        except Exception:
            return self
        else:
            new_locals.transmogrify(self.__cell__)
            return result


def _forward_code(self):
    if self.__code__ is not None:
        return self.__code__
    arg = self.__forward_arg__
    try:
        self.__code__ = compile(_rewrite_star_unpack(arg), "<string>", "eval")
    except SyntaxError:
        raise SyntaxError(f"Forward reference must be an expression -- got {arg!r}")
    return self.__code__


# How tightly an expression binds, as ast.unparse counts it.
_TUPLE, _TEST, _CMP, _EXPR, _BXOR, _BAND, _SHIFT, _ARITH, _TERM, _FACTOR, _POWER, _ATOM = range(1, 13)


class _Text:
    """The source text of an expression. ``level`` is one of the numbers
    above; ``items`` is the text of a tuple without its parentheses, which
    a subscript leaves out."""

    __slots__ = ("text", "level", "items")

    def __init__(self, text, level=_ATOM, items=None):
        self.text = text
        self.level = level
        self.items = items

    def at(self, level):
        """The text where only what binds as tightly as ``level`` can stand."""
        return self.text if self.level >= level else "(" + self.text + ")"


def _constant_text(value):
    if value is ...:
        return _Text("...")
    if isinstance(value, (float, complex)):
        return _Text(repr(value).replace("inf", "1e309").replace("nan", "(1e309-1e309)"))
    return _Text(repr(value))


def _comma_separated(parts):
    """The items of a tuple: a single one keeps its comma."""
    texts = [part.at(_TEST) for part in parts]
    return texts[0] + "," if len(texts) == 1 else ", ".join(texts)


def _tuple_text(parts):
    if not parts:
        return _Text("()")
    items = _comma_separated(parts)
    return _Text(items, _TUPLE, items)


class _Stringifier:
    # Must match the slots on ForwardRef, so we can turn an instance of one into an
    # instance of the other in place.
    __slots__ = ForwardRef.__slots__

    def __init__(
        self,
        node,
        globals=None,
        owner=None,
        is_class=False,
        cell=None,
        *,
        stringifier_dict,
        extra_names=None,
    ):
        # Either a _Text or a simple str (for the common case where a ForwardRef
        # represent a single name).
        assert isinstance(node, (_Text, str))
        self.__arg__ = None
        self.__forward_is_argument__ = False
        self.__forward_is_class__ = is_class
        self.__forward_module__ = None
        self.__code__ = None
        self.__text_node__ = node
        self.__globals__ = globals
        self.__extra_names__ = extra_names
        self.__cell__ = cell
        self.__owner__ = owner
        self.__stringifier_dict__ = stringifier_dict
        self.__resolved_str_cache__ = None  # Needed for ForwardRef

    def __convert_to_text(self, other):
        if isinstance(other, _Stringifier):
            if isinstance(other.__text_node__, str):
                return _Text(other.__text_node__), other.__extra_names__
            return other.__text_node__, other.__extra_names__
        elif (
            # In STRING format we don't bother with the create_unique_name() dance;
            # it's better to emit the repr() of the object instead of an opaque name.
            self.__stringifier_dict__.format == Format.STRING
            or other is None
            or type(other) in (str, int, float, bool, complex)
        ):
            return _constant_text(other), None
        elif type(other) is dict:
            extra_names = {}
            items = []
            for key, value in other.items():
                new_key, new_extra_names = self.__convert_to_text(key)
                if new_extra_names is not None:
                    extra_names.update(new_extra_names)
                new_value, new_extra_names = self.__convert_to_text(value)
                if new_extra_names is not None:
                    extra_names.update(new_extra_names)
                items.append(new_key.at(_TEST) + ": " + new_value.at(_TEST))
            return _Text("{" + ", ".join(items) + "}"), extra_names
        elif type(other) in (list, tuple, set):
            extra_names = {}
            elts = []
            for elt in other:
                new_elt, new_extra_names = self.__convert_to_text(elt)
                if new_extra_names is not None:
                    extra_names.update(new_extra_names)
                elts.append(new_elt)
            if type(other) is tuple:
                return _tuple_text(elts), extra_names
            items = ", ".join([elt.at(_TEST) for elt in elts])
            if type(other) is list:
                return _Text("[" + items + "]"), extra_names
            return _Text("{" + (items or "*()") + "}"), extra_names
        else:
            name = self.__stringifier_dict__.create_unique_name()
            return _Text(name), {name: other}

    def __convert_to_text_getitem(self, other):
        if isinstance(other, slice):
            extra_names = {}

            def conv(obj):
                if obj is None:
                    return None
                new_obj, new_extra_names = self.__convert_to_text(obj)
                if new_extra_names is not None:
                    extra_names.update(new_extra_names)
                return new_obj

            lower, upper, step = conv(other.start), conv(other.stop), conv(other.step)
            text = ("" if lower is None else lower.at(_TEST)) + ":"
            if upper is not None:
                text += upper.at(_TEST)
            if step is not None:
                text += ":" + step.at(_TEST)
            return _Text(text), extra_names
        else:
            return self.__convert_to_text(other)

    def __get_text(self):
        node = self.__text_node__
        if isinstance(node, str):
            return _Text(node)
        return node

    def __make_new(self, node, extra_names=None):
        new_extra_names = {}
        if self.__extra_names__ is not None:
            new_extra_names.update(self.__extra_names__)
        if extra_names is not None:
            new_extra_names.update(extra_names)
        stringifier = _Stringifier(
            node,
            self.__globals__,
            self.__owner__,
            self.__forward_is_class__,
            stringifier_dict=self.__stringifier_dict__,
            extra_names=new_extra_names or None,
        )
        self.__stringifier_dict__.stringifiers.append(stringifier)
        return stringifier

    # Must implement this since we set __eq__. We hash by identity so that
    # stringifiers in dict keys are kept separate.
    def __hash__(self):
        return id(self)

    def __getitem__(self, other):
        # Special case, to avoid stringifying references to class-scoped variables
        # as '__classdict__["x"]'.
        if self.__text_node__ == "__classdict__":
            raise KeyError
        if isinstance(other, tuple):
            extra_names = {}
            elts = []
            for elt in other:
                new_elt, new_extra_names = self.__convert_to_text_getitem(elt)
                if new_extra_names is not None:
                    extra_names.update(new_extra_names)
                elts.append(new_elt)
            other = _tuple_text(elts)
        else:
            other, extra_names = self.__convert_to_text_getitem(other)
        index = other.items or other.at(_TEST)
        return self.__make_new(_Text(self.__get_text().at(_ATOM) + "[" + index + "]"), extra_names)

    def __getattr__(self, attr):
        return self.__make_new(_Text(self.__get_text().at(_ATOM) + "." + attr))

    def __call__(self, *args, **kwargs):
        extra_names = {}
        parts = []
        for arg in args:
            new_arg, new_extra_names = self.__convert_to_text(arg)
            if new_extra_names is not None:
                extra_names.update(new_extra_names)
            parts.append(new_arg.at(_TEST))
        for key, value in kwargs.items():
            new_value, new_extra_names = self.__convert_to_text(value)
            if new_extra_names is not None:
                extra_names.update(new_extra_names)
            parts.append(key + "=" + new_value.at(_TEST))
        return self.__make_new(_Text(self.__get_text().at(_ATOM) + "(" + ", ".join(parts) + ")"), extra_names)

    def __iter__(self):
        yield self.__make_new(_Text("*" + self.__get_text().at(_EXPR)))

    def __repr__(self):
        if isinstance(self.__text_node__, str):
            return self.__text_node__
        return self.__text_node__.text

    def __format__(self, format_spec):
        raise TypeError("Cannot stringify annotation containing string formatting")

    def __binary(self, left, operator, level, right, extra_names):
        # Only ** takes an operand of its own level on the right.
        right_associative = operator == "**"
        return self.__make_new(_Text(
            left.at(level + right_associative) + " " + operator + " " + right.at(level + (not right_associative)),
            level), extra_names)

    def _make_binop(operator, level):
        def binop(self, other):
            rhs, extra_names = self.__convert_to_text(other)
            return self.__binary(self.__get_text(), operator, level, rhs, extra_names)

        return binop

    __add__ = _make_binop("+", _ARITH)
    __sub__ = _make_binop("-", _ARITH)
    __mul__ = _make_binop("*", _TERM)
    __matmul__ = _make_binop("@", _TERM)
    __truediv__ = _make_binop("/", _TERM)
    __mod__ = _make_binop("%", _TERM)
    __lshift__ = _make_binop("<<", _SHIFT)
    __rshift__ = _make_binop(">>", _SHIFT)
    __or__ = _make_binop("|", _EXPR)
    __xor__ = _make_binop("^", _BXOR)
    __and__ = _make_binop("&", _BAND)
    __floordiv__ = _make_binop("//", _TERM)
    __pow__ = _make_binop("**", _POWER)

    del _make_binop

    def _make_rbinop(operator, level):
        def rbinop(self, other):
            new_other, extra_names = self.__convert_to_text(other)
            return self.__binary(new_other, operator, level, self.__get_text(), extra_names)

        return rbinop

    __radd__ = _make_rbinop("+", _ARITH)
    __rsub__ = _make_rbinop("-", _ARITH)
    __rmul__ = _make_rbinop("*", _TERM)
    __rmatmul__ = _make_rbinop("@", _TERM)
    __rtruediv__ = _make_rbinop("/", _TERM)
    __rmod__ = _make_rbinop("%", _TERM)
    __rlshift__ = _make_rbinop("<<", _SHIFT)
    __rrshift__ = _make_rbinop(">>", _SHIFT)
    __ror__ = _make_rbinop("|", _EXPR)
    __rxor__ = _make_rbinop("^", _BXOR)
    __rand__ = _make_rbinop("&", _BAND)
    __rfloordiv__ = _make_rbinop("//", _TERM)
    __rpow__ = _make_rbinop("**", _POWER)

    del _make_rbinop

    def _make_compare(operator):
        def compare(self, other):
            rhs, extra_names = self.__convert_to_text(other)
            return self.__make_new(
                _Text(self.__get_text().at(_EXPR) + " " + operator + " " + rhs.at(_EXPR), _CMP), extra_names)

        return compare

    __lt__ = _make_compare("<")
    __le__ = _make_compare("<=")
    __eq__ = _make_compare("==")
    __ne__ = _make_compare("!=")
    __gt__ = _make_compare(">")
    __ge__ = _make_compare(">=")

    del _make_compare

    def _make_unary_op(operator):
        def unary_op(self):
            return self.__make_new(_Text(operator + self.__get_text().at(_FACTOR), _FACTOR))

        return unary_op

    __invert__ = _make_unary_op("~")
    __pos__ = _make_unary_op("+")
    __neg__ = _make_unary_op("-")

    del _make_unary_op


class _StringifierDict(dict):
    def __init__(self, namespace, *, globals=None, owner=None, is_class=False, format, cells=None):
        super().__init__(namespace)
        self.namespace = namespace
        self.globals = globals
        self.owner = owner
        self.is_class = is_class
        self.stringifiers = []
        self.next_id = 1
        self.format = format
        self.cells = cells or {}

    def __missing__(self, key):
        fwdref = _Stringifier(
            key,
            globals=self.globals,
            owner=self.owner,
            is_class=self.is_class,
            cell=self.cells.get(key),
            stringifier_dict=self,
        )
        self.stringifiers.append(fwdref)
        return fwdref

    def transmogrify(self, cell_dict):
        for obj in self.stringifiers:
            obj.__arg__ = repr(obj)
            obj.__text_node__ = None
            obj.__stringifier_dict__ = None  # not needed for ForwardRef
            obj.__class__ = ForwardRef
            if cell_dict is not None and obj.__cell__ is None:
                obj.__cell__ = cell_dict

    def create_unique_name(self):
        name = f"__annotationlib_name_{self.next_id}__"
        self.next_id += 1
        return name


class _FakeGlobals(int):
    """The format that a compiled __annotate__ takes names from.

    It equals VALUE_WITH_FAKE_GLOBALS. The second body of the function reads
    ``_pcc_names`` and calls it for each name it uses: ``every`` says whether
    that is every name or only one that has no value.
    """

    def __new__(cls, names, every):
        self = super().__new__(cls, Format.VALUE_WITH_FAKE_GLOBALS)
        self.names = names
        self.every = every
        self.asked = False
        return self

    @property
    def _pcc_names(self):
        self.asked = True
        return self.names

    def annotations_of(self, cls):
        """The annotations of a class in the format asked for: those of a
        dataclass's __init__ are its classes' (function_annotations.py)."""
        return get_annotations(cls, format=self.names.format)


def call_evaluate_function(evaluate, format, *, owner=None):
    """Call an evaluate function. Evaluate functions are normally generated for
    the value of type aliases and the bounds, constraints, and defaults of
    type parameter objects.
    """
    return call_annotate_function(evaluate, format, owner=owner, _is_evaluate=True)


def call_annotate_function(annotate, format, *, owner=None, _is_evaluate=False):
    """Call an __annotate__ function. __annotate__ functions are normally
    generated by the compiler to defer the evaluation of annotations. They
    can be called with any of the format arguments in the Format enum, but
    compiler-generated __annotate__ functions only support the VALUE format.
    This function provides additional functionality to call __annotate__
    functions with the FORWARDREF and STRING formats.

    *annotate* must be an __annotate__ function, which takes a single argument
    and returns a dict of annotations.

    *format* must be a member of the Format enum or one of the corresponding
    integer values.

    *owner* can be the object that owns the annotations (i.e., the module,
    class, or function that the __annotate__ function derives from). With the
    FORWARDREF format, it is used to provide better evaluation capabilities
    on the generated ForwardRef objects.

    """
    if format == Format.VALUE_WITH_FAKE_GLOBALS:
        raise ValueError("The VALUE_WITH_FAKE_GLOBALS format is for internal use only")
    try:
        return annotate(format)
    except NotImplementedError:
        pass
    if format == Format.STRING:
        # STRING is implemented by calling the annotate function in a special
        # environment where every name lookup results in an instance of _Stringifier.
        # _Stringifier supports every dunder operation and returns a new _Stringifier.
        # At the end, we get a dictionary that mostly contains _Stringifier objects (or
        # possibly constants if the annotate function uses them directly). We then
        # convert each of those into a string to get an approximation of the
        # original source.

        # Attempt to call with VALUE_WITH_FAKE_GLOBALS to check if it is implemented
        # See: https://github.com/python/cpython/issues/138764
        # Only fail on NotImplementedError
        try:
            annotate(Format.VALUE_WITH_FAKE_GLOBALS)
        except NotImplementedError:
            # Both STRING and VALUE_WITH_FAKE_GLOBALS are not implemented: fallback to VALUE
            return annotations_to_string(annotate(Format.VALUE))
        except Exception:
            pass

        fake = _FakeGlobals(_StringifierDict({}, format=format), True)
        annos = annotate(fake)
        if not fake.asked:
            return _stringify_single(annos) if _is_evaluate else annotations_to_string(annos)
        if _is_evaluate:
            return _stringify_single(annos)
        return {
            key: _stringify_single(val)
            for key, val in annos.items()
        }
    elif format == Format.FORWARDREF:
        # FORWARDREF is implemented similarly to STRING, but there are two changes,
        # at the beginning and the end of the process.
        # First, while in STRING all name lookups result in _Stringifier objects,
        # in FORWARDREF defined names have their real values.
        # Second, instead of returning strings, we want to return either real values
        # or ForwardRef objects. To do this, we keep track of all _Stringifier objects
        # created while the annotation is being evaluated, and at the end we convert
        # them all to ForwardRef objects by assigning to __class__. To make this
        # technique work, we have to ensure that the _Stringifier and ForwardRef
        # classes share the same attributes.
        # We use this technique because while the annotations are being evaluated,
        # we want to support all operations that the language allows, including even
        # __getattr__ and __eq__, and return new _Stringifier objects so we can accurately
        # reconstruct the source. But in the dictionary that we eventually return, we
        # want to return objects with more user-friendly behavior, such as an __eq__
        # that returns a bool and an defined set of attributes.
        is_class = isinstance(owner, type)
        cell_dict = _cells(annotate)
        globals = _StringifierDict(
            {},
            globals=annotate.__globals__,
            owner=owner,
            is_class=is_class,
            format=format,
            cells=cell_dict,
        )
        fake = _FakeGlobals(globals, False)
        try:
            result = annotate(fake)
        except NotImplementedError:
            # FORWARDREF and VALUE_WITH_FAKE_GLOBALS not supported, fall back to VALUE
            return annotate(Format.VALUE)
        except Exception:
            if not fake.asked:
                raise
        else:
            globals.transmogrify(cell_dict)
            return result

        # Try again, but do not provide any globals. This allows us to return
        # a value in certain cases where an exception gets raised during evaluation.
        globals = _StringifierDict(
            {},
            globals=annotate.__globals__,
            owner=owner,
            is_class=is_class,
            format=format,
            cells=cell_dict,
        )
        result = annotate(_FakeGlobals(globals, True))
        globals.transmogrify(cell_dict)
        if _is_evaluate:
            if isinstance(result, ForwardRef):
                return result.evaluate(format=Format.FORWARDREF)
            else:
                return result
        else:
            return {
                key: (
                    val.evaluate(format=Format.FORWARDREF)
                    if isinstance(val, ForwardRef)
                    else val
                )
                for key, val in result.items()
            }
    elif format == Format.VALUE:
        # Should be impossible because __annotate__ functions must not raise
        # NotImplementedError for this format.
        raise RuntimeError("annotate function does not support VALUE format")
    else:
        raise ValueError(f"Invalid format: {format!r}")


def _cells(annotate):
    """The cells of the variables around ``annotate`` by name, or None."""
    closure = getattr(annotate, "__closure__", None)
    if not closure:
        return None
    return dict(zip(annotate.__code__.co_freevars, closure, strict=True))


def _stringify_single(anno):
    if anno is ...:
        return "..."
    # We have to handle str specially to support PEP 563 stringified annotations.
    elif isinstance(anno, str):
        return anno
    else:
        return repr(anno)


def get_annotate_from_class_namespace(obj):
    """Retrieve the annotate function from a class namespace dictionary.

    Return None if the namespace does not contain an annotate function.
    This is useful in metaclass ``__new__`` methods to retrieve the annotate function.
    """
    try:
        return obj["__annotate__"]
    except KeyError:
        return obj.get("__annotate_func__", None)


def get_annotations(
    obj, *, globals=None, locals=None, eval_str=False, format=Format.VALUE
):
    """Compute the annotations dict for an object.

    obj may be a callable, class, module, or other object with
    __annotate__ or __annotations__ attributes.
    Passing any other object raises TypeError.

    The *format* parameter controls the format in which annotations are returned,
    and must be a member of the Format enum or its integer equivalent.
    For the VALUE format, the __annotations__ is tried first; if it
    does not exist, the __annotate__ function is called. The
    FORWARDREF format uses __annotations__ if it exists and can be
    evaluated, and otherwise falls back to calling the __annotate__ function.
    The STRING format tries __annotate__ first, and falls back to
    using __annotations__, stringified using annotations_to_string().

    This function handles several details for you:

      * If eval_str is true, values of type str will
        be un-stringized using eval().  This is intended
        for use with stringized annotations
        ("from __future__ import annotations").
      * If obj doesn't have an annotations dict, returns an
        empty dict.  (Functions and methods always have an
        annotations dict; classes, modules, and other types of
        callables may not.)
      * Ignores inherited annotations on classes.  If a class
        doesn't have its own annotations dict, returns an empty dict.
      * All accesses to object members and dict values are done
        using getattr() and dict.get() for safety.
      * Always, always, always returns a freshly-created dict.

    eval_str controls whether or not values of type str are replaced
    with the result of calling eval() on those values:

      * If eval_str is true, eval() is called on values of type str.
      * If eval_str is false (the default), values of type str are unchanged.

    globals and locals are passed in to eval(); see the documentation
    for eval() for more information.  If either globals or locals is
    None, this function may replace that value with a context-specific
    default, contingent on type(obj):

      * If obj is a module, globals defaults to obj.__dict__.
      * If obj is a class, globals defaults to
        sys.modules[obj.__module__].__dict__ and locals
        defaults to the obj class namespace.
      * If obj is a callable, globals defaults to obj.__globals__,
        although if obj is a wrapped function (using
        functools.update_wrapper()) it is first unwrapped.
    """
    if eval_str and format != Format.VALUE:
        raise ValueError("eval_str=True is only supported with format=Format.VALUE")

    match format:
        case Format.VALUE:
            # For VALUE, we first look at __annotations__
            ann = _get_dunder_annotations(obj)

            # If it's not there, try __annotate__ instead
            if ann is None:
                ann = _get_and_call_annotate(obj, format)
        case Format.FORWARDREF:
            # For FORWARDREF, we use __annotations__ if it exists
            try:
                ann = _get_dunder_annotations(obj)
            except Exception:
                pass
            else:
                if ann is not None:
                    return dict(ann)

            # But if __annotations__ threw a NameError, we try calling __annotate__
            ann = _get_and_call_annotate(obj, format)
            if ann is None:
                # If that didn't work either, we have a very weird object: evaluating
                # __annotations__ threw NameError and there is no __annotate__. In that case,
                # we fall back to trying __annotations__ again.
                ann = _get_dunder_annotations(obj)
        case Format.STRING:
            # For STRING, we try to call __annotate__
            ann = _get_and_call_annotate(obj, format)
            if ann is not None:
                return dict(ann)
            # But if we didn't get it, we use __annotations__ instead.
            ann = _get_dunder_annotations(obj)
            if ann is not None:
                return annotations_to_string(ann)
        case Format.VALUE_WITH_FAKE_GLOBALS:
            raise ValueError("The VALUE_WITH_FAKE_GLOBALS format is for internal use only")
        case _:
            raise ValueError(f"Unsupported format {format!r}")

    if ann is None:
        if isinstance(obj, type) or callable(obj):
            return {}
        raise TypeError(f"{obj!r} does not have annotations")

    if not ann:
        return {}

    if not eval_str:
        return dict(ann)

    if globals is None or locals is None:
        if isinstance(obj, type):
            # class
            obj_globals = None
            module_name = getattr(obj, "__module__", None)
            if module_name:
                module = sys.modules.get(module_name, None)
                if module:
                    obj_globals = getattr(module, "__dict__", None)
            obj_locals = dict(vars(obj))
            unwrap = obj
        elif isinstance(obj, types.ModuleType):
            # module
            obj_globals = getattr(obj, "__dict__")
            obj_locals = None
            unwrap = None
        elif callable(obj):
            # this includes types.Function, types.BuiltinFunctionType,
            # types.BuiltinMethodType, functools.partial, functools.singledispatch,
            # "class funclike" from Lib/test/test_inspect... on and on it goes.
            obj_globals = getattr(obj, "__globals__", None)
            obj_locals = None
            unwrap = obj
        else:
            obj_globals = obj_locals = unwrap = None

        if unwrap is not None:
            # Use an id-based visited set to detect cycles in the __wrapped__
            # and functools.partial.func chain (e.g. f.__wrapped__ = f).
            # On cycle detection we stop and use whatever __globals__ we have
            # found so far, mirroring the approach of inspect.unwrap().
            _seen_ids = {id(unwrap)}
            while True:
                if hasattr(unwrap, "__wrapped__"):
                    candidate = unwrap.__wrapped__
                    if id(candidate) in _seen_ids:
                        break
                    _seen_ids.add(id(candidate))
                    unwrap = candidate
                    continue
                if functools := sys.modules.get("functools"):
                    if isinstance(unwrap, functools.partial):
                        candidate = unwrap.func
                        if id(candidate) in _seen_ids:
                            break
                        _seen_ids.add(id(candidate))
                        unwrap = candidate
                        continue
                break
            if hasattr(unwrap, "__globals__"):
                obj_globals = unwrap.__globals__

        if globals is None:
            globals = obj_globals
        if locals is None:
            locals = obj_locals

    # "Inject" type parameters into the local namespace
    # (unless they are shadowed by assignments *in* the local namespace),
    # as a way of emulating annotation scopes when calling `eval()`
    if type_params := getattr(obj, "__type_params__", ()):
        if locals is None:
            locals = {}
        locals = {param.__name__: param for param in type_params} | locals

    return_value = {
        key: value if not isinstance(value, str)
        else eval(_rewrite_star_unpack(value), globals, locals)
        for key, value in ann.items()
    }
    return return_value


def type_repr(value):
    """Convert a Python value to a format suitable for use with the STRING format.

    This is intended as a helper for tools that support the STRING format but do
    not have access to the code that originally produced the annotations. It uses
    repr() for most objects.

    """
    if isinstance(value, (type, types.FunctionType, types.BuiltinFunctionType)):
        module = value.__module__
        if module is None:
            # Built-in methods have __module__ set to None; recover the module
            # from the bound object (the class itself for class-bound methods).
            obj = getattr(value, "__self__", None)
            if obj is not None:
                cls = obj if isinstance(obj, type) else type(obj)
                module = cls.__module__
        if module is None or module == "builtins":
            return value.__qualname__
        return f"{module}.{value.__qualname__}"
    if value is ...:
        return "..."
    return repr(value)


def annotations_to_string(annotations):
    """Convert an annotation dict containing values to approximately the STRING format.

    Always returns a fresh a dictionary.
    """
    return {
        n: t if isinstance(t, str) else type_repr(t)
        for n, t in annotations.items()
    }


def _rewrite_star_unpack(arg):
    """If the given argument annotation expression is a star unpack e.g. `'*Ts'`
       rewrite it to a valid expression.
       """
    if arg.lstrip().startswith("*"):
        return f"({arg},)[0]"  # E.g. (*Ts,)[0] or (*tuple[int, int],)[0]
    else:
        return arg


def _get_and_call_annotate(obj, format):
    """Get the __annotate__ function and call it.

    May not return a fresh dictionary.
    """
    annotate = getattr(obj, "__annotate__", None)
    if annotate is not None:
        ann = call_annotate_function(annotate, format, owner=obj)
        if not isinstance(ann, dict):
            raise ValueError(f"{obj!r}.__annotate__ returned a non-dict")
        return ann
    return None


_BASE_GET_ANNOTATIONS = type.__dict__["__annotations__"].__get__


def _get_dunder_annotations(obj):
    """Return the annotations for an object, checking that it is a dictionary.

    Does not return a fresh dictionary.
    """
    # This special case is needed to support types defined under
    # from __future__ import annotations, where accessing the __annotations__
    # attribute directly might return annotations for the wrong class.
    if isinstance(obj, type):
        try:
            ann = _BASE_GET_ANNOTATIONS(obj)
        except AttributeError:
            # For static types, the descriptor raises AttributeError.
            return None
    else:
        ann = getattr(obj, "__annotations__", None)
        if ann is None:
            return None

    if not isinstance(ann, dict):
        raise ValueError(f"{obj!r}.__annotations__ is neither a dict nor None")
    return ann
