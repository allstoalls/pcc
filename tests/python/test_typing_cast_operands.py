"""Typing aliases and cast() calls must preserve Python evaluation order.

https://docs.python.org/3.15/library/typing.html#typing.cast
"""

import pytest

from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


PROVIDER = """import typing as T
from typing import cast as as_type

def select(value):
    return T.cast("_T", value)

def collect(value):
    events = []
    def mark(name, obj):
        events.append(name)
        return obj
    result = T.cast(mark("hint", str), mark("value", value))
    print(events, result is value, as_type("other", value) is value)

    def fail():
        events.append("stop")
        raise ValueError("hint failed")

    try:
        as_type(fail(), mark("unexpected", value))
    except ValueError as exc:
        print(str(exc), events)

def cleanup():
    events = []
    class Hint:
        def __del__(self):
            events.append("dropped")
    def value():
        events.append("evaluated")
        raise ValueError("value failed")
    try:
        as_type(Hint(), value())
    except ValueError:
        print(events)

def shadow(typing, val):
    return typing.cast("spelling", val)

def shadow_alias(T, val):
    return T.cast("application", val)
"""

PROGRAM = """import provider

class Reader:
    def cast(self, kind, val):
        return kind, val[0]

def main():
    value = [42]
    print(provider.select(value) is value)
    provider.collect(value)
    provider.cleanup()
    print(provider.shadow(Reader(), value))
    print(provider.shadow_alias(Reader(), value))

main()
"""

EXPECTED = """True
['hint', 'value'] True True
hint failed ['hint', 'value', 'stop']
['evaluated', 'dropped']
('spelling', 42)
('application', 42)
"""


def test_simple_cast_does_not_load_the_runtime_binder():
    from pcc.frontends.python.pipeline_import_scan import _source_typing_value_modules

    source = 'import typing as T\nresult = T.cast("hint", value)\n'
    assert _source_typing_value_modules(source) == []


@pytest.mark.parametrize("call, imports", [
    ("T.cast(T.Callable[[int], int], value)", {"_typing_aliases": "Callable"}),
    ("T.cast(*hints, value)", {"_typing_forms": "cast"}),
    ("T.cast(str, value, typ=int)", {"_typing_forms": "cast"}),
    ("T.cast(val=value, typ=str)", {"_typing_forms": "cast"}),
])
def test_cast_discovery_and_rewrite_agree(call, imports):
    from pcc.frontends.python.pipeline_exports import module_import_origins
    from pcc.frontends.python.pipeline_import_scan import _source_typing_value_modules
    from pcc.frontends.python.py_lift import parse_and_lift

    source = f"import typing as T\nresult = {call}\n"
    module = parse_and_lift(source, "cast_operands.py", "cast_operands")
    origins = module_import_origins(module.body)
    providers = _source_typing_value_modules(source)
    for owner, exported in imports.items():
        assert (owner, exported) in origins.values()
        assert owner in providers


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_cast_keeps_both_arguments_and_their_order(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    (tmp_path / "provider.py").write_text(PROVIDER)
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(
        PROGRAM, EXPECTED, tmp_path, python_program_compiler, mode, explicit_owned_runtime,
        capfd, provenance_probe="2",
    )
