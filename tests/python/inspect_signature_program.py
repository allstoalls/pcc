import functools
import inspect
from inspect import Parameter, Signature


def everything(a, b=1, /, c=2, *args, d, e="x", **kw):
    return a


def nothing():
    pass


def keywords_only(*, key, other=(1, "two")):
    pass


class Plain:
    pass


class Constructed:
    def __init__(self, size, *, name=None):
        self.size = size

    def method(self, x, y=3):
        return x

    @classmethod
    def made(cls, z):
        return cls(z)

    @staticmethod
    def loose(q, *, r=5):
        return q

    def __call__(self, only, /):
        return only


class Allocated:
    def __new__(cls, first, second=2):
        return object.__new__(cls)


class Below(Constructed):
    pass


class BothBelow(Allocated):
    def __init__(self, first, second=2, *rest):
        pass


class Meta(type):
    def __call__(cls, wide, *, tall=1):
        return type.__call__(cls)


class Shaped(metaclass=Meta):
    pass


class Described:
    __signature__ = Signature([Parameter("given", Parameter.POSITIONAL_ONLY)])


def outer(k):
    def inner(m, n=k):
        return k
    return inner


@functools.wraps(everything)
def wrapper(*args, **kwargs):
    return everything(*args, **kwargs)


def renamed(*args):
    return args


renamed.__signature__ = Signature([Parameter("shown", Parameter.KEYWORD_ONLY, default=7)])


def show(label, value, **options):
    try:
        print(label, inspect.signature(value, **options))
    except (TypeError, ValueError) as error:
        print(label, type(error).__name__, error)


print("signatures")
show("everything", everything)
show("nothing", nothing)
show("keywords_only", keywords_only)
show("inner", outer(9))
show("lambda", lambda t, u=4, *v: t)
show("function in class", Constructed.method)
show("bound method", Constructed(1).method)
show("classmethod", Constructed.made)
show("staticmethod", Constructed.loose)
show("callable object", Constructed(1))
show("class", Constructed)
show("inherited", Below)
show("class with __new__", Allocated)
show("class with both", BothBelow)
show("plain class", Plain)
show("metaclass call", Shaped)
show("described", Described)
show("wrapper", wrapper)
show("wrapper itself", wrapper, follow_wrapped=False)
show("given signature", renamed)
show("number", 5)

print("partial")
show("leading", functools.partial(everything, 1, 2, 3))
show("by keyword", functools.partial(everything, 1, c=5))
show("keyword only", functools.partial(keywords_only, key=1))
show("nested", functools.partial(functools.partial(everything, 1), 2, e="z"))
held = functools.partial(keywords_only, key=1)
print(held.func is keywords_only, held.args, held.keywords)

print("function attributes")
for function in [everything, nothing, keywords_only, outer(9), Constructed.method, Constructed.loose]:
    print(function.__name__, function.__defaults__, function.__kwdefaults__)
print(everything.__kwdefaults__ is everything.__kwdefaults__)

print("parameters")
signature = inspect.signature(everything)
for name, parameter in signature.parameters.items():
    print(name, parameter.name, parameter.kind, int(parameter.kind), parameter.kind.description,
          parameter.default is Parameter.empty, parameter.annotation is Parameter.empty, repr(parameter))
print(repr(signature), signature.return_annotation is Signature.empty)
print(Parameter.VAR_KEYWORD, repr(Parameter.KEYWORD_ONLY), Parameter.POSITIONAL_ONLY < Parameter.KEYWORD_ONLY)
values = list(signature.parameters.values())
print(values[-1].kind is Parameter.VAR_KEYWORD, values[0].kind is inspect._ParameterKind.POSITIONAL_ONLY)
changed = values[0].replace(name="z", kind=Parameter.POSITIONAL_OR_KEYWORD, default=8, annotation=int)
print(changed, repr(changed), changed == values[0], changed == changed.replace())
print(signature == inspect.signature(everything), signature == inspect.signature(nothing), signature != inspect.signature(wrapper))
print(hash(signature) == hash(inspect.signature(everything)))
print(signature.replace(parameters=values[:2], return_annotation=str))
print(Signature([Parameter("p", Parameter.KEYWORD_ONLY), Parameter("q", Parameter.KEYWORD_ONLY)])
      == Signature([Parameter("q", Parameter.KEYWORD_ONLY), Parameter("p", Parameter.KEYWORD_ONLY)]))
print(Signature([changed], return_annotation="Plain"), Signature([changed], return_annotation=Plain))
print(signature.format(max_width=20))

print("errors")


def error_of(function, *args, **kwargs):
    try:
        print("no error", function(*args, **kwargs))
    except (TypeError, ValueError) as error:
        print(type(error).__name__, error)


error_of(Parameter, "a b", Parameter.KEYWORD_ONLY)
error_of(Parameter, "class", Parameter.KEYWORD_ONLY)
error_of(Parameter, 5, Parameter.KEYWORD_ONLY)
error_of(Parameter, "a", 9)
error_of(Parameter, "a", Parameter.VAR_POSITIONAL, default=1)
error_of(Signature, [Parameter("a", Parameter.KEYWORD_ONLY), Parameter("b", Parameter.POSITIONAL_ONLY)])
error_of(Signature, [Parameter("a", Parameter.POSITIONAL_ONLY, default=1), Parameter("b", Parameter.POSITIONAL_ONLY)])
error_of(Signature, [Parameter("a", Parameter.KEYWORD_ONLY), Parameter("a", Parameter.KEYWORD_ONLY)])

print("bind")
bound = signature.bind(1, 2, 3, 4, 5, d=6, f=7)
print(bound, bound.args, bound.kwargs, bound.signature is signature)
bound = signature.bind(1, d=2)
print(bound.arguments, bound.args, bound.kwargs)
bound.apply_defaults()
print(bound.arguments, bound.args, bound.kwargs)
print(signature.bind_partial(), signature.bind_partial(1, e=2).kwargs)
print(bound == signature.bind(1, 1, 2, d=2, e="x"), signature.bind(1, d=2) == signature.bind(1, d=2))
simple = inspect.signature(Constructed(1).method)
error_of(simple.bind)
error_of(simple.bind, 1, 2, 3)
error_of(simple.bind, 1, x=2)
error_of(simple.bind, 1, z=2)
error_of(signature.bind, 1)
error_of(inspect.signature(Constructed(1)).bind, only=1)
error_of(inspect.signature(nothing).bind, 1)
error_of(inspect.signature(keywords_only).bind)
error_of(inspect.signature(keywords_only).bind, 1)

print("full argument specification")
for value in [everything, nothing, keywords_only, Constructed(1).method, Constructed.made, Constructed.loose, wrapper]:
    print(inspect.getfullargspec(value))
error_of(inspect.getfullargspec, 5)

print("kinds of callable")
for value in [everything, Constructed(1).method, Constructed.made, Constructed, Constructed(1), len, [].append, 5]:
    print(inspect.isfunction(value), inspect.ismethod(value), inspect.isbuiltin(value), inspect.isclass(value),
          inspect.ismethoddescriptor(value), inspect.isroutine(value))
