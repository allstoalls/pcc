"""Phase D1 — descriptor protocol contract.

Locks the contract for descriptor lookup, ``@property`` /
``@classmethod`` / ``@staticmethod`` decorators, and ``__set_name__``
/ ``__slots__`` per ``docs/issues/python-data-model-gaps.md`` Phase
D1.

All tests xfail until D1 lands; flip xfail markers as each sub-protocol
is implemented. Sub-protocols (in implementation order):

1. ``@property`` getter / setter / deleter
2. ``@classmethod`` (cls-as-first-arg dispatch)
3. ``@staticmethod`` (no implicit first arg)
4. Data-descriptor priority (descriptor's ``__get__`` wins over
   ``instance.__dict__``)
5. Non-data descriptor: instance dict overrides descriptor
6. ``__set_name__`` (class-body callback)
7. ``__slots__`` storage layout (no ``__dict__``)
"""
from __future__ import annotations

import subprocess
import textwrap

import pytest

from tests.python import owned_regression_support

explicit_owned_runtime = owned_regression_support.explicit_owned_runtime


DECLARATIONS = """class Setting:
    def __init__(self, value):
        self.value = value

    def __get__(self, obj, owner):
        if obj is None:
            return self
        return self.value

class Token:
    def __init__(self, value):
        self.value = value

class Collect(type):
    def __new__(mcls, name, bases, namespace):
        for key, item in list(namespace.items()):
            if isinstance(item, Token):
                namespace[key] = item.value
        return super().__new__(mcls, name, bases, namespace)

class Base(metaclass=Collect):
    pass
"""

FIELDS = """import declarations as d

class Options:
    size: int = d.Setting(41)
    same = size

    def read(self):
        return self.size

    class Nested(d.Base):
        title: str = d.Token("hello")
        enabled: bool = d.Token(True)

class Preset:
    limit: int = d.Token(3)

    def read(self):
        return self.limit

    def change(self):
        self.limit = 7
"""


def test_class_body_keeps_the_initializer_object_and_the_annotation(tmp_path):
    """https://docs.python.org/3.15/reference/datamodel.html#creating-the-class-object"""
    from pcc.frontends.python.pipeline_context import build_closed_world_context
    from pcc.frontends.python.py_ast import Assign, ClassDef, DynType, FuncDef, IntType
    from pcc.frontends.python.type_infer import infer_module

    names = ["declarations", "config"]
    paths = [tmp_path / (name + ".py") for name in names]
    paths[0].write_text(DECLARATIONS)
    paths[1].write_text(FIELDS)
    parsed, exports, derived = build_closed_world_context([str(p) for p in paths], names)
    own = exports.pop("config")
    module = infer_module(parsed[1], external_exports=exports, own_exports=own, derived_class_map=derived)
    options = next(s for s in module.body if isinstance(s, ClassDef) and s.name == "Options")
    bindings = {s.targets[0].ident: s for s in options.body if isinstance(s, Assign)}
    assert isinstance(bindings["size"].annotation, IntType)
    assert bindings["size"].targets[0].ty.name == "Setting"
    assert bindings["same"].value.ty.name == "Setting"
    read = next(s for s in options.body if isinstance(s, FuncDef) and s.name == "read")
    assert isinstance(read.body[0].value.ty, DynType)
    assert "size" not in own["Options"]["field_names"]
    assert dict(own["Preset"]["field_types"])["limit"] == ("dyn",)


@pytest.mark.parametrize("statement", [
    "size: int = Setting(1)",
    "def f():\n    size: int = Setting(1)",
    "class C:\n    size: int = 'invalid'",
])
def test_an_annotation_does_not_refuse_another_value(statement):
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    infer_module(parse_and_lift(DECLARATIONS + "\n" + statement + "\n", "settings.py", "settings"))


@pytest.mark.parametrize("statement", [
    "from pcc import i64\nclass C:\n    size: i64 = Setting(1)",
    "__pcc_runtime_port__ = True\nclass C:\n    size: int = Setting(1)",
    "import pcc\n@pcc.valueclass\nclass C:\n    size: int = Setting(1)",
])
def test_an_annotation_that_is_a_layout_refuses_another_value(statement):
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module
    from pcc.frontends.python.types import PyFrontendError

    source = DECLARATIONS + "\n" + statement + "\n"
    with pytest.raises(PyFrontendError, match="cannot assign"):
        infer_module(parse_and_lift(source, "settings.py", "settings"))


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_descriptor_and_metaclass_defaults_match_cpython(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    (tmp_path / "declarations.py").write_text(DECLARATIONS)
    (tmp_path / "config.py").write_text(FIELDS)
    program = """from config import Options, Preset

print(Options.size is Options.same, Options().read() + 1)
print(Options.__annotations__["size"] is int)
print(Options.Nested.title, Options.Nested().enabled)
print(Options.Nested.__annotations__["enabled"] is bool)
preset = Preset()
print(preset.read() is Preset.limit, preset.read().value)
preset.change()
print(preset.read(), Preset.limit.value)
"""
    mode = request.node.callspec.params["python_program_compiler"]
    owned_regression_support.assert_owned_program(
        program, "True 42\nTrue\nhello True\nTrue\nTrue 3\n7 3\n", tmp_path, python_program_compiler,
        mode, explicit_owned_runtime, capfd, provenance_probe="2",
    )


def _compile_and_run(tmp_path, source: str) -> subprocess.CompletedProcess[str]:
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
    compile_python(str(src), str(exe), ir_scaffold_mode="on")
    return subprocess.run(
        [str(exe)], capture_output=True, text=True, timeout=20,
    )


# ---------------------------------------------------------------------------
# @property getter / setter / deleter
# ---------------------------------------------------------------------------


def test_property_getter_basic(tmp_path):
    result = _compile_and_run(tmp_path, """
        class Box:
            def __init__(self, v):
                self._v = v
            @property
            def value(self):
                return self._v

        def main() -> None:
            b = Box(42)
            print(b.value)  # Should call getter, not return descriptor
            print(type(b.value).__name__)  # Should be 'int'

        if __name__ == "__main__":
            main()
        """)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().split("\n") == ["42", "int"]


def test_property_fget_can_alias_an_instance_method(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "property_fget_alias.py"
    exe = tmp_path / "property_fget_alias.out"
    src.write_text(
        textwrap.dedent(
            """
            class Box:
                @property
                def value(self):
                    return 42

                get_value = value.fget

            print(Box().get_value())
            """
        ),
        encoding="utf-8",
    )
    compile_python(
        str(src),
        str(exe),
        ir_scaffold_mode="on",
        backend="self",
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "42\n"


def test_cached_property_getter_basic(tmp_path):
    result = _compile_and_run(tmp_path, """
        from functools import cached_property

        class Box:
            def __init__(self, v):
                self._v = v

            @cached_property
            def value(self):
                return self._v

        def main() -> None:
            box = Box(42)
            print(box.value)

        if __name__ == "__main__":
            main()
        """)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "42"


def test_property_setter(tmp_path):  # passes today — locked by D1 baseline
    result = _compile_and_run(tmp_path, """
        class Box:
            def __init__(self):
                self._v = 0
            @property
            def value(self):
                return self._v
            @value.setter
            def value(self, x):
                self._v = x * 2  # double on assignment

        def main() -> None:
            b = Box()
            b.value = 21
            print(b.value)

        if __name__ == "__main__":
            main()
        """)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "42"


def test_property_readonly_raises(tmp_path):
    result = _compile_and_run(tmp_path, """
        class Box:
            @property
            def value(self):
                return 7

        def main() -> None:
            b = Box()
            try:
                b.value = 10  # no setter — must raise AttributeError
                print("no_error")
            except AttributeError:
                print("AttributeError")

        if __name__ == "__main__":
            main()
        """)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "AttributeError"


# ---------------------------------------------------------------------------
# @classmethod / @staticmethod
# ---------------------------------------------------------------------------


def test_classmethod_binds_class(tmp_path):  # passes today — locked by D1 baseline
    result = _compile_and_run(tmp_path, """
        class Counter:
            count = 0
            @classmethod
            def incr(cls):
                cls.count = cls.count + 1
                return cls.count

        def main() -> None:
            print(Counter.incr())  # 1
            print(Counter.incr())  # 2
            c = Counter()
            print(c.incr())        # 3 (method called via instance still binds class)

        if __name__ == "__main__":
            main()
        """)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().split("\n") == ["1", "2", "3"]


def test_staticmethod_no_self(tmp_path):  # passes today — locked by D1 baseline
    result = _compile_and_run(tmp_path, """
        class M:
            @staticmethod
            def add(a, b):
                return a + b

        def main() -> None:
            print(M.add(3, 4))    # via class
            m = M()
            print(m.add(5, 6))    # via instance — must NOT pass m as self

        if __name__ == "__main__":
            main()
        """)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().split("\n") == ["7", "11"]


# ---------------------------------------------------------------------------
# Descriptor priority — data descriptor beats instance __dict__
# ---------------------------------------------------------------------------


def test_data_descriptor_overrides_instance_dict(tmp_path):
    """If class has a data descriptor (with __set__) for attr X, accessing
    instance.X must call descriptor.__get__ even when X is also in
    instance.__dict__. This is core to property semantics."""
    result = _compile_and_run(tmp_path, """
        class Desc:
            def __get__(self, obj, owner):
                return "desc-get"
            def __set__(self, obj, value):
                pass

        class Box:
            x = Desc()

        def main() -> None:
            b = Box()
            # Force-stuff x into instance dict via dict access:
            b.__dict__["x"] = "instance"
            # Lookup must still go to Desc.__get__ because Desc has __set__
            print(b.x)

        if __name__ == "__main__":
            main()
        """)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "desc-get"


def test_non_data_descriptor_loses_to_instance_dict(tmp_path):
    """If descriptor has __get__ but NOT __set__, instance.__dict__ wins.
    This is how regular methods work — they're non-data descriptors."""
    result = _compile_and_run(tmp_path, """
        class Desc:
            def __get__(self, obj, owner):
                return "desc-get"
            # No __set__

        class Box:
            x = Desc()

        def main() -> None:
            b = Box()
            b.__dict__["x"] = "instance"
            # Non-data: instance dict wins
            print(b.x)

        if __name__ == "__main__":
            main()
        """)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "instance"


# ---------------------------------------------------------------------------
# __set_name__ — class-body callback
# ---------------------------------------------------------------------------


def test_set_name_called_at_class_creation(tmp_path):
    result = _compile_and_run(tmp_path, """
        class Tag:
            def __set_name__(self, owner, name):
                self.attached_to = name

        class Holder:
            x = Tag()
            y = Tag()

        def main() -> None:
            print(Holder.x.attached_to)
            print(Holder.y.attached_to)

        if __name__ == "__main__":
            main()
        """)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().split("\n") == ["x", "y"]


# ---------------------------------------------------------------------------
# __slots__ — fixed-attribute storage
# ---------------------------------------------------------------------------


def test_slots_basic_storage(tmp_path):
    result = _compile_and_run(tmp_path, """
        class Point:
            __slots__ = ("x", "y")

        def main() -> None:
            p = Point()
            p.x = 3
            p.y = 4
            print(p.x + p.y)

        if __name__ == "__main__":
            main()
        """)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "7"


def test_slots_rejects_unknown_attribute(tmp_path):
    result = _compile_and_run(tmp_path, """
        class Point:
            __slots__ = ("x", "y")

        def main() -> None:
            p = Point()
            try:
                p.z = 5  # 'z' not in __slots__ — must raise AttributeError
                print("no_error")
            except AttributeError:
                print("AttributeError")

        if __name__ == "__main__":
            main()
        """)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "AttributeError"


def test_slots_no_dict(tmp_path):
    result = _compile_and_run(tmp_path, """
        class Point:
            __slots__ = ("x",)

        def main() -> None:
            p = Point()
            try:
                _ = p.__dict__   # __slots__ classes have no __dict__
                print("has_dict")
            except AttributeError:
                print("no_dict")

        if __name__ == "__main__":
            main()
        """)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "no_dict"


def test_property_aliases_preserve_lexical_replacements(tmp_path):
    result = _compile_and_run(tmp_path, """
        import gc
        events = []
        def record(label):
            events.append(label)
            return label
        class Box:
            @property
            def value(self, token=record('get')):
                return 42
            before = value
            get_value = value.fget
            marker = record('middle')
            @value.setter
            def value(self, new_value, token=record('set')):
                self.saved = new_value
            after_set = value
            before_alias = before
            @value.deleter
            def value(self, token=record('del')):
                self.saved = 0
        def main():
            assert events == ['get', 'middle', 'set', 'del']
            assert Box.before is Box.before_alias
            assert Box.before is not Box.after_set
            assert Box.after_set is not Box.value
            assert Box.before.fset is None and Box.before.fdel is None
            assert Box.after_set.fset is Box.value.fset
            assert Box.after_set.fdel is None
            assert Box.get_value is Box.before.fget
            assert Box.get_value is Box.value.fget
            obj = Box()
            saved = obj.get_value
            gc.collect()
            assert saved() == 42
            obj.value = 9
            assert obj.saved == 9
            del obj.value
            assert obj.saved == 0
            print('property-alias-order-ok')
        if __name__ == '__main__':
            main()
    """)
    assert result.returncode == 0, result.stderr
    assert result.stdout == 'property-alias-order-ok\n'


def test_property_accessors_with_extra_parameters_bind_like_python(tmp_path):
    # ``property`` passes only (obj) or (obj, value); defaults, *args and
    # **kwargs of the accessor are bound as an ordinary call binds them.
    result = _compile_and_run(tmp_path, """
        class Box:
            def __init__(self, v):
                self.value = v
            @property
            def value(self, scale=1):
                return self._v * scale
            @value.setter
            def value(self, new, offset=100):
                self._v = new + offset
            @value.deleter
            def value(self, *extra, **named):
                self._v = len(extra) + len(named)
            def bump(self):
                self.value = self.value + 1
                return self.value
            def clear(self):
                del self.value
                return self._v
        class Spread:
            @property
            def items(self, *rest):
                return rest
            @items.setter
            def items(self, *rest):
                self.saved = rest
        def main():
            b = Box(1)
            print(b.value)
            b.value = 5
            print(b.value)
            print(b.bump())
            del b.value
            print(b._v)
            b.value = 2
            print(b.clear())
            s = Spread()
            print(s.items)
            s.items = 7
            print(s.saved)
            print('accessor-arity-ok')
        if __name__ == '__main__':
            main()
    """)
    assert result.returncode == 0, result.stderr
    assert result.stdout == '101\n105\n206\n0\n0\n()\n(7,)\naccessor-arity-ok\n'


def test_metaclass_property_getter_default_binds_like_python(tmp_path):
    result = _compile_and_run(tmp_path, """
        class Meta(type):
            @property
            def label(cls, suffix='!'):
                return cls.__name__ + suffix
        class Thing(metaclass=Meta):
            pass
        def main():
            print(Thing.label)
            print('meta-accessor-ok')
        if __name__ == '__main__':
            main()
    """)
    assert result.returncode == 0, result.stderr
    assert result.stdout == 'Thing!\nmeta-accessor-ok\n'


def test_property_later_accessor_default_failure_preserves_exception(tmp_path):
    result = _compile_and_run(tmp_path, """
        events = []
        def record(label):
            events.append(label)
            return label
        def fail():
            events.append('fail')
            raise ValueError('later-property-default')
        try:
            class Box:
                @property
                def value(self, token=record('get')):
                    return token
                original = value
                callback = value.fget
                marker = record('middle')
                @value.setter
                def value(self, new_value, token=fail()):
                    pass
        except ValueError as error:
            assert str(error) == 'later-property-default'
            assert events == ['get', 'middle', 'fail']
            print('property-default-error-ok')
    """)
    assert result.returncode == 0, result.stderr
    assert result.stdout == 'property-default-error-ok\n'
