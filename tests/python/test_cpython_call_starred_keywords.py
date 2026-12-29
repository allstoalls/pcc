"""``f(*args, name=value)`` on a callable that pcc knows only at run time."""
import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.codegen import layer1
from pcc.frontends.python.py_lift import parse_and_lift


def _ir(call, mode):
    # A module that compiles alone has no source for os and calls it dynamically.
    source = f"import os\n\ndef change(args, more):\n    return {call}\n"
    typed = type_infer.infer_module(parse_and_lift(source, "program.py", "program"))
    generator = layer1.L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode=mode)
    return str(generator.generate(typed))


@pytest.mark.parametrize("mode", ["off", "on"])
@pytest.mark.parametrize("call", [
    "os.chmod(*args, follow_symlinks=True)",
    "os.chmod('a', *args, dir_fd=more(), follow_symlinks=True)",
])
def test_the_iterable_is_expanded_and_the_keywords_become_a_dictionary(call, mode):
    text = _ir(call, mode)
    assert " @py_cpy_call_list_kwdict(" in text.replace("declare ptr @py_cpy_call_list_kwdict(", "")
    assert "= call ptr @py_cpy_call_kw(" not in text


@pytest.mark.parametrize("mode", ["off", "on"])
def test_a_keyword_before_the_iterable_is_refused(mode):
    with pytest.raises(NotImplementedError, match=r"keyword before \*args"):
        _ir("os.chmod(follow_symlinks=more(), *args)", mode)
