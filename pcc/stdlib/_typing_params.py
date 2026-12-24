"""typing's ParamSpec, TypeVarTuple, Unpack and Concatenate at run time."""

from _pcc_type_alias import GenericAlias
from _typing import NoDefault, TypeVar, _Evaluator, _GenericAlias, _SpecialForm, _type_check, _type_repr
from _typing_forms import _is_param_expr


class ParamSpecArgs:
    _is_param_expr = True

    def __init__(self, origin):
        self.__origin__ = origin

    def __repr__(self):
        return self.__origin__.__name__ + ".args"

    def __eq__(self, other):
        if not isinstance(other, ParamSpecArgs):
            return NotImplemented
        return self.__origin__ == other.__origin__


class ParamSpecKwargs:
    _is_param_expr = True

    def __init__(self, origin):
        self.__origin__ = origin

    def __repr__(self):
        return self.__origin__.__name__ + ".kwargs"

    def __eq__(self, other):
        if not isinstance(other, ParamSpecKwargs):
            return NotImplemented
        return self.__origin__ == other.__origin__


class ParamSpec(TypeVar):
    """Parameter specification variable (typing.ParamSpec)."""

    _is_param_expr = True

    def __init__(self, name, *, bound=None, covariant=False, contravariant=False,
                 infer_variance=False, default=NoDefault):
        super().__init__(name, bound=bound, covariant=covariant, contravariant=contravariant,
                         infer_variance=infer_variance, default=default)

    @property
    def args(self):
        return ParamSpecArgs(self)

    @property
    def kwargs(self):
        return ParamSpecKwargs(self)

    def __typing_subst__(self, arg):
        if isinstance(arg, (list, tuple)):
            return tuple(_type_check(a, "Expected a type.") for a in arg)
        if not _is_param_expr(arg):
            raise TypeError("Expected a list of types, an ellipsis, ParamSpec, or Concatenate. Got " + str(arg))
        return arg

    def __typing_prepare_subst__(self, alias, args):
        params = alias.__parameters__
        index = params.index(self)
        if index == len(args) and self.has_default():
            args = args + (self.__default__,)
        if index >= len(args):
            raise TypeError("Too few arguments for " + str(alias))
        if len(params) == 1 and not _is_param_expr(args[0]):
            return (args,)
        if isinstance(args[index], list):
            return args[:index] + (tuple(args[index]),) + args[index + 1:]
        return args


class TypeVarTuple:
    """Type variable tuple (typing.TypeVarTuple)."""

    def __init__(self, name, *, bound=None, covariant=False, contravariant=False,
                 infer_variance=False, default=NoDefault):
        if covariant and contravariant:
            raise ValueError("Bivariant types are not supported.")
        if infer_variance and (covariant or contravariant):
            raise ValueError("Variance cannot be specified with infer_variance.")
        self.__name__ = name
        self.__bound__ = bound
        self.__covariant__ = bool(covariant)
        self.__contravariant__ = bool(contravariant)
        self.__infer_variance__ = bool(infer_variance)
        self._default = default
        self._later = None      # the function that gives the default
        self._evaluators = {}

    @property
    def __default__(self):
        if self._later is not None:
            self._default = self._later()
            self._later = None
        return self._default

    @property
    def evaluate_default(self):
        return self._evaluators["default"] if self._evaluators else _Evaluator(None, self._default)

    def __repr__(self):
        if self.__infer_variance__:
            return self.__name__
        if self.__covariant__:
            return "+" + self.__name__
        if self.__contravariant__:
            return "-" + self.__name__
        return "~" + self.__name__

    def has_default(self):
        return self._later is not None or self._default is not NoDefault

    def __iter__(self):
        yield Unpack[self]

    def __typing_subst__(self, arg):
        raise TypeError("Substitution of bare TypeVarTuple is not supported")

    def __typing_prepare_subst__(self, alias, args):
        params = alias.__parameters__
        left = params.index(self)
        for param in params[left + 1:]:
            if isinstance(param, TypeVarTuple):
                raise TypeError("More than one TypeVarTuple parameter in " + str(alias))
        right = len(params) - left - 1
        if left + right > len(args):
            raise TypeError("Too few arguments for " + str(alias) + "; actual " + str(len(args))
                            + ", expected at least " + str(len(params) - 1))
        stop = len(args) - right
        replacement = args[left:stop]
        if not replacement and self.has_default():
            replacement = tuple(self.__default__)
        return args[:left] + (replacement,) + args[stop:]


def _later_parameter(is_tuple, name, default):
    """``*name`` or ``**name`` of a type parameter list, whose default is a
    function, called when it is first read, or None."""
    if is_tuple:
        result = TypeVarTuple(name, infer_variance=True)
        result._later = default
    else:
        result = ParamSpec(name, infer_variance=True)
        if default is not None:
            result._later["default"] = default
    if default is not None:
        result._evaluators["default"] = _Evaluator(default)
    return result


class _UnpackGenericAlias(_GenericAlias):
    def __repr__(self):
        return "typing.Unpack[" + _type_repr(self.__args__[0]) + "]"

    def __getitem__(self, args):
        if self.__typing_is_unpacked_typevartuple__:
            return args
        return super().__getitem__(args)

    @property
    def __typing_unpacked_tuple_args__(self):
        arg = self.__args__[0]
        if isinstance(arg, (_GenericAlias, GenericAlias)):
            if arg.__origin__ is not tuple:
                raise TypeError("Unpack[...] must be used with a tuple type")
            return arg.__args__
        return None

    @property
    def __typing_is_unpacked_typevartuple__(self):
        return isinstance(self.__args__[0], TypeVarTuple)


def _unpack(form, parameters):
    return _UnpackGenericAlias(form, (_type_check(parameters, repr(form) + " accepts only single type."),))


Unpack = _SpecialForm("Unpack", _unpack)


class _ConcatenateGenericAlias(_GenericAlias):
    _is_param_expr = True

    def copy_with(self, args):
        last = args[-1]
        if isinstance(last, (list, tuple)):
            return tuple(args[:-1]) + tuple(last)
        if isinstance(last, _ConcatenateGenericAlias):
            args = tuple(args[:-1]) + last.__args__
        return _ConcatenateGenericAlias(self.__origin__, args)


def _concatenate(form, parameters):
    if parameters == ():
        raise TypeError("Cannot take a Concatenate of no types.")
    if not isinstance(parameters, tuple):
        parameters = (parameters,)
    if not (parameters[-1] is ... or isinstance(parameters[-1], ParamSpec)):
        raise TypeError("The last parameter to Concatenate should be a ParamSpec variable or ellipsis.")
    message = "Concatenate[arg, ...]: each arg must be a type."
    checked = tuple(_type_check(p, message) for p in parameters[:-1])
    return _ConcatenateGenericAlias(form, checked + (parameters[-1],))


Concatenate = _SpecialForm("Concatenate", _concatenate)


for _class in (ParamSpec, ParamSpecArgs, ParamSpecKwargs, TypeVarTuple, _UnpackGenericAlias, _ConcatenateGenericAlias):
    _class.__module__ = "typing"
