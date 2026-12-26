"""Keep Python attribute keys distinct from backend symbol spellings.

https://docs.python.org/3.15/library/functions.html#getattr
"""

import pytest

from pcc.backend.self_backend_parse import check_simple_symbol_name
from pcc.frontends.python.symbol_names import identifier_symbol
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


PROGRAM = """class Config:
    pass

def read(obj):
    return (getattr(obj, 'a-b', 'absent'), getattr(obj, 'a_b'),
            getattr(obj, 'a$u2d$b'), getattr(obj, 'a.b'))

def main():
    c = Config()
    setattr(c, 'a-b', 10)
    setattr(c, 'a_b', 20)
    setattr(c, 'a$u2d$b', 30)
    setattr(c, 'a.b', 40)
    print(read(c))
    delattr(c, 'a-b')
    print(read(c))

main()
"""


def test_printable_ascii_attribute_keys_are_unique_safe_symbol_components():
    names = [f"a{chr(value)}b" for value in range(32, 127)]
    names.extend(["a$u2d$b", "a$u2e$b", "a$$b", "aβb", "a$u3b2$b"])
    symbols = [identifier_symbol(key) for key in names]
    assert len(set(symbols)) == len(names)
    for symbol in symbols:
        check_simple_symbol_name(".pyattr." + symbol)
    assert identifier_symbol("a-b") == "a$u2d$b"
    assert identifier_symbol("a_b") == "a_b"


@pytest.mark.parametrize("target", [
    "arm64-apple-darwin", "x86_64-unknown-linux-gnu",
    "aarch64-unknown-linux-gnu", "x86_64-pc-windows-msvc",
])
def test_hyphens_escape_in_the_symbol_only(target):
    from pcc.backend.owned_object_emit import emit_owned_object
    from tests.python.test_shared_call_binding import _emit

    ir = _emit(PROGRAM, target)
    assert '@.pyattr.a$u2d$b = internal constant [4 x i8] c"\\61\\2D\\62\\00"' in ir
    assert "@.pyattr.a$$u2d$$b = " in ir
    assert "@.pyattr.a-b" not in ir
    assert emit_owned_object(ir, target)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_attribute_lookup_and_deletion_match_cpython(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(
        PROGRAM, "(10, 20, 30, 40)\n('absent', 20, 30, 40)\n", tmp_path,
        python_program_compiler, mode, explicit_owned_runtime, capfd, provenance_probe="2",
    )
