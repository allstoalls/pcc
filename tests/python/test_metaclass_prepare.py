"""A class whose metaclass defines ``__prepare__`` is built from the namespace
that the hook returns, whether or not the metaclass defines ``__new__`` too."""
from __future__ import annotations

import pytest

from tests.python.runtime_body_model import RUNTIME, load_functions
from tests.python.test_unproven_receiver_field_access import _run_both

_METHOD = '''
def prepared_method(self):
    return "prepared:" + self.label
'''

_HOOK_RUNS = '''
class Meta(type):
    @classmethod
    def __prepare__(mcls, name, bases):
        print("prepare", name, bases)
        ns = {"prepared": prepared_method}
        ns["extra"] = 5
        return ns


class Host(metaclass=Meta):
    label = "body"

    def body(self):
        return self.prepared() + ":body"


host = Host()
print(host.label, Host.extra, host.prepared(), host.body())
'''

_HOOK_AND_BASE = '''
class Base(type):
    def __new__(mcls, name, bases, ns):
        ns["from_base"] = name
        return super().__new__(mcls, name, bases, ns)


class Meta(Base):
    @classmethod
    def __prepare__(mcls, name, bases):
        return {"marker": "prepared", "count": 4}


class Host(metaclass=Meta):
    count = 9


class Child(Host):
    pass


class Bad(type):
    @classmethod
    def __prepare__(mcls, name, bases):
        raise ValueError("no " + name)


print(Host.marker, Host.count + 1, Host.from_base, type(Host))
print(Child.marker, Child.count, type(Child))
try:
    class Broken(metaclass=Bad):
        x = 1
except ValueError as error:
    print(error)
'''

_NOT_A_MAPPING = '''
class Meta(type):
    @classmethod
    def __prepare__(mcls, name, bases):
        return 42


class NoItems:
    pass


class Meta2(type):
    @classmethod
    def __prepare__(mcls, name, bases):
        return NoItems()


try:
    class Host(metaclass=Meta):
        x = 1
except TypeError as error:
    print(error)
try:
    class Host2(metaclass=Meta2):
        x = 1
except TypeError as error:
    print(error)
'''

_DATA_DESCRIPTOR = '''
class Descriptor:
    def __init__(self) -> None:
        self.last = "unset"

    def __get__(self, obj, owner):
        return "get:" + obj.__name__ + ":" + owner.__name__ + ":" + self.last

    def __set__(self, obj, value) -> None:
        print("set:" + obj.__name__ + ":" + value)
        self.last = value

    def __delete__(self, obj) -> None:
        print("delete:" + obj.__name__)
        self.last = "deleted"

class Meta(type):
    desc = Descriptor()

class Host(metaclass=Meta):
    pass

def main() -> None:
    print(Host.desc)
    Host.desc = "next"
    print(Host.desc)
    del Host.desc
    print(Host.desc)
if __name__ == "__main__":
    main()
'''


# The mapping sees the lookup of __name__ and the store of __classdictcell__.
_SEEN_BY_THE_MAPPING = '''
class Names(dict):
    def __getitem__(self, name):
        print("get", name)
        return dict.__getitem__(self, name)

    def __setitem__(self, name, value):
        print("set", name)
        dict.__setitem__(self, name, value)


class Meta(type):
    @classmethod
    def __prepare__(meta, name, bases):
        return Names()


class Plain(metaclass=Meta):
    value = 1

    def method(self):
        return self.value


class Annotated(metaclass=Meta):
    value = 1

    def method(self, other: int) -> str:
        return "x"


class Fields(metaclass=Meta):
    size: int = 3


print(Plain.__module__, Annotated.__module__, Fields.__annotations__)


class Conditional(metaclass=Meta):
    if len("ab") == 2:
        def inner(self):
            return 2
    else:
        other = 1


class Bare(metaclass=Meta):
    """Text."""
    word = "a"
    pair = [n for n in range(2)]


class Own(metaclass=Meta):
    __name__ = "renamed"
    where = __name__


print(Bare.__module__, Own.__module__, Own.where, sorted(Conditional.__dict__))
'''


@pytest.mark.parametrize("failure", [None, AttributeError, LookupError])
def test_prepare_lookup_distinguishes_absence_from_lookup_errors(failure):
    """Look up the hook once even when the static method table has no entry."""
    missing, meta, hook = object(), object(), object()
    lookups, releases, pending = [], [], []
    prepared = {"marker": 1}

    def lookup(receiver, key):
        lookups.append((receiver, key))
        if failure is not None:
            pending.append(failure())
            return missing
        return hook

    env = {
        "null": lambda: missing, "ptr_is_null": lambda value: value is missing,
        "cstr": lambda name: name, "_ptr_is_class": lambda obj: False,
        "py_obj_getattr_maybe": lookup, "py_err_occurred": lambda: bool(pending),
        "py_current_exception": lambda: pending[0], "py_clear_exception": pending.clear,
        "py_exc_builtin_class": lambda kind: {6: AttributeError}[kind], "py_exc_matches": isinstance,
        "py_tuple_new": lambda count: [None] * count, "py_tuple_set_item": list.__setitem__,
        "py_obj_call": lambda fn, args, kw: prepared if (fn, args, kw) == (hook, ["C", ()], {}) else missing,
        "py_decref": releases.append, "py_dict_new": dict, "_check_prepared_namespace": lambda cls, ns: 0,
    }
    load_functions(RUNTIME / "py_class.py", {"py_metaclass_prepare"}, env)
    result = env["py_metaclass_prepare"](meta, "C", (), {})
    assert lookups == [(meta, "__prepare__")]
    if failure is LookupError:
        assert result is missing and len(pending) == 1 and type(pending[0]) is LookupError
    elif failure is AttributeError:
        assert result == {} and not pending
    else:
        assert result is prepared and not pending
    assert releases == ([] if failure else [["C", ()], hook])


_DYNAMIC_HOOKS = '''
def create_namespace(mcls, name, bases):
    print("visited", mcls.__name__, name, len(bases))
    return {"seed": 6}

Parent = type("Parent", (type,), {"__prepare__": classmethod(create_namespace)})
Child = type("Child", (Parent,), {})

class One(metaclass=Child):
    first = seed + 1

print(One.first)


class Factory:
    def __prepare__(self, name, bases):
        return {"ready": name}

    def __call__(self, name, bases, ns):
        return type(name, bases, ns)


class Two(metaclass=Factory()):
    second = ready

print(Two.second)


class Invalid(Factory):
    def __prepare__(self, name, bases):
        return 1


try:
    class Bad(metaclass=Invalid()):
        pass
except TypeError as error:
    print(error)


class Lookup:
    def __get__(self, instance, owner):
        print("lookup")
        raise RuntimeError("lookup error")


class Raises(type):
    __prepare__ = Lookup()


try:
    class Missing(metaclass=Raises):
        print("unreachable")
except RuntimeError as error:
    print(error)


class Broken(Factory):
    def __prepare__(self, name, bases):
        raise AttributeError("inside hook")


try:
    class NoBody(metaclass=Broken()):
        print("unreachable")
except AttributeError as error:
    print(error)
'''


@pytest.mark.parametrize("program, library", (
    (_METHOD + _HOOK_RUNS, None),
    ("from lib import prepared_method\n" + _HOOK_RUNS, _METHOD),
    (_HOOK_AND_BASE, None),
    (_NOT_A_MAPPING, None),
    (_DATA_DESCRIPTOR, None),
    (_SEEN_BY_THE_MAPPING, None),
    (_DYNAMIC_HOOKS, None),
), ids=("own-method", "imported-method", "inherited-new", "not-a-mapping", "data-descriptor",
        "seen-by-the-mapping", "dynamic-hooks"))
def test_class_statements_match_cpython(tmp_path, threaded_pcc_runtime_archive, program, library):
    names = ["main"]
    (tmp_path / "main.py").write_text(program, encoding="utf-8")
    if library is not None:
        (tmp_path / "lib.py").write_text(library, encoding="utf-8")
        names.append("lib")
    _run_both(tmp_path, names, threaded_pcc_runtime_archive)
