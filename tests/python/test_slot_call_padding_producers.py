"""Text/byte padding preserves dynamically inferred receiver ownership."""
from __future__ import annotations

import re
import textwrap

import pytest

from tests.python.owned_regression_support import (
    assert_owned_program,
    assert_reference_program,
    explicit_owned_runtime,
)
from tests.python.test_shared_call_binding import _emit, _function
from tests.python.test_slot_call_subscript_producers import _assert_immediate_publication


def _assert_loaded_method_publication(text):
    """The generic arm calls the loaded method from its operands' roots, and
    the runtime publishes the result into the root passed last."""
    rows = re.findall(r"= call [^\n]*@py_obj_call_(?:vector_borrowed_roots|loaded_method_owned_roots)\(([^\n]*)\)", text)
    assert rows
    for row in rows:
        assert re.search(r"ptr %[\w.$]*(?:result|operand|output)[\w.$]*(?:, i64 1)?$", row), row


@pytest.mark.parametrize("method", ("ljust", "rjust"))
@pytest.mark.parametrize("annotation", ("", ": str", ": bytes", ": bytearray"))
@pytest.mark.parametrize("site", ("return", "argument", "default", "later-error"))
def test_padding_result_and_arguments_have_owning_slots(method, annotation, site):
    # The native routes serve only operands their contract proves
    # (text_method_contract): an int width and a fill literal of the
    # receiver's own family. A dynamic receiver may be either family, so it
    # pads with the width alone; unproven operands bind the member
    # (test_unproven_padding_operands_bind_the_member).
    fill = {"": "", ": str": ", '_'", ": bytes": ", b'_'", ": bytearray": ", b'_'"}[annotation]
    expression = "value." + method + "(width()" + fill + ")"
    prefix = ("def width() -> int:\n    return 8\n"
              "def later():\n    raise ValueError('later')\n"
              "def take(*, value, later=None, **extras):\n    return value\n")
    if site == "return":
        body = "    return " + expression + "\n"
    elif site == "default":
        body = "    def target(value=" + expression + "):\n        return value\n    return target()\n"
    else:
        body = "    return take(value=" + expression + (", later=later()" if site == "later-error" else "") + ")\n"
    text = _emit(prefix + "def probe(value" + annotation + "):\n" + body)
    families = ("str", "bytes") if not annotation else (("str",) if annotation == ": str" else ("bytes",))
    for family in families:
        _assert_immediate_publication(text, "py_" + family + "_" + method)
    assert "strict.nolib.stub" not in text
    assert "@py_index_i64_checked_slots(" in text
    if not annotation:
        # Any other receiver loads its method; nothing is bound for one call.
        assert "padding.generic" in text
        assert "padding.method" in text
        assert "@py_obj_load_method(" in text
        _assert_loaded_method_publication(text)


@pytest.mark.parametrize("annotation", ("", ": str", ": bytes", ": bytearray"))
def test_unproven_padding_operands_bind_the_member(annotation):
    # width() declares no type and fill() is no literal, so no native route
    # may trust them: the call binds the receiver's own member, which takes
    # width through __index__ and checks fill with CPython's errors. A
    # dynamic receiver loads its method and publishes the result at once; a
    # typed one binds the member and its slot call writes the output root.
    body = _function(_emit("def width():\n    return 8\ndef fill():\n    return b'_'\n"
                           "def probe(value" + annotation + "):\n"
                           "    return value.ljust(width(), fill())\n"))
    assert "@py_bytes_ljust(" not in body and "@py_str_ljust(" not in body
    if annotation:
        assert "@py_obj_getattr(" in body and re.search(r"@py_obj_call_(?:slots|value_roots|vector_borrowed_roots)\(", body)
    else:
        assert "@py_obj_load_method(" in body
        _assert_loaded_method_publication(body)


def test_archive_padding_retains_dynamic_encode_result():
    # This is the original archive member's loop shape: the iteration loses
    # field's string type, so encode() and ljust() both infer DynType. The
    # zip() width is unproven too, so ljust binds the receiver's member: the
    # loaded method's result is published before the encoded receiver retires.
    text = _emit('''def probe(name: str, payload: bytes):
    fields = (name, "0", "0", "0", "100644", str(len(payload)))
    widths = (16, 12, 6, 6, 8, 10)
    header = b""
    for field, width in zip(fields, widths):
        value = field.encode("ascii")
        header += value.ljust(width)
    return header
''')
    body = _function(text)
    assert "@py_obj_load_method(" in body
    _assert_loaded_method_publication(body)


def test_section_padding_retains_dynamic_chained_receiver():
    text = _emit('''def take(*, value, **extras):
    return value
def probe(sections):
    result = []
    for name, payload in sections:
        result.append(take(value=name.encode().ljust(8, b"\\0")))
    return result
''')
    # The chained receiver is dynamic and the call has a fill, which the
    # native bytes helper does not validate: the receiver's member binds it.
    body = _function(text)
    assert "@py_obj_load_method(" in body
    _assert_loaded_method_publication(body)


PROGRAM = textwrap.dedent('''\
    import gc
    events = []
    class Width:
        def __index__(self):
            events.append('index')
            gc.collect()
            return 6
    class BadWidth:
        def __index__(self):
            events.append('bad-index')
            gc.collect()
            raise ValueError('width')
    class Custom:
        def ljust(self, width, fill):
            events.append('custom')
            gc.collect()
            return (width, fill)
        def rjust(self, width, fill):
            events.append('custom-right')
            gc.collect()
            return (width, fill)
    def width():
        events.append('width')
        return Width()
    def fill(value):
        events.append('fill')
        gc.collect()
        return value
    def left(value, mark):
        return value.ljust(width(), fill(mark))
    def right(value, mark):
        return value.rjust(width(), fill(mark))
    def bad(value):
        return value.ljust(BadWidth(), fill(b'_'))
    def later():
        events.append('later')
        gc.collect()
        return None
    def fail():
        gc.collect()
        raise ValueError('later')
    def take(*, value, other=None, **extras):
        gc.collect()
        return value
    def main():
        assert take(value=left(b'ab', b'_'), other=later()) == b'ab____'
        assert events == ['width', 'fill', 'index', 'later']
        events.clear()
        assert right('hé', '.') == '....hé'
        assert events == ['width', 'fill', 'index']
        events.clear()
        padded = left(bytearray(b'ab'), b'0')
        assert padded == bytearray(b'ab0000')
        assert type(padded) is bytearray
        assert events == ['width', 'fill', 'index']
        events.clear()
        custom = left(Custom(), b'_')
        assert type(custom[0]) is Width
        assert custom[1] == b'_'
        assert events == ['width', 'fill', 'custom']
        events.clear()
        custom_right = right(Custom(), b'_')
        assert type(custom_right[0]) is Width
        assert events == ['width', 'fill', 'custom-right']
        events.clear()
        try:
            bad(b'ab')
        except ValueError as error:
            assert str(error) == 'width'
        else:
            raise AssertionError('width exception lost')
        assert events == ['fill', 'bad-index']
        events.clear()
        try:
            take(value=left(b'ab', b'_'), other=fail())
        except ValueError as error:
            assert str(error) == 'later'
        else:
            raise AssertionError('later exception lost')
        assert events == ['width', 'fill', 'index']
        header = b''
        for field, size in zip(('abc', '7'), (5, 3)):
            value = field.encode('ascii')
            header += value.ljust(size)
        assert header == b'abc  7  '
        for name in ('.text', '.data'):
            assert len(name.encode().ljust(8, b'\\0')) == 8
        print('PADDING_PRODUCERS_OK')
    main()
''')


def test_padding_program_reference(tmp_path):
    assert_reference_program(PROGRAM, "PADDING_PRODUCERS_OK\n", tmp_path)


def test_padding_program_owned_lowering():
    # Every padding call in PROGRAM has an operand its contract cannot prove
    # (a Width object, a fill() result, a zip() width), so each binds the
    # receiver's member and publishes the loaded result before any input
    # owner retires. test_padding_program_reference and _native run them.
    text = _emit(PROGRAM)
    for symbol in ("left", "right", "bad"):
        body = _function(text, "user_binding_" + symbol)
        assert not re.search(r"\bcall\b[^\n]*@py_(?:bytes|str)_[lr]just\(", body)
        assert "@py_obj_load_method(" in body
        _assert_loaded_method_publication(body)


def test_padding_helper_native_export_and_caller_signature():
    from tests.python.test_native_file_re_result_handoff import (
        test_regex_helper_native_exports_and_callers,
    )
    test_regex_helper_native_exports_and_callers(
        "_emit_owned_padding_method", ("self", "expr"), (False, False),
    )


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_padding_program_native(python_program_compiler, request,
                                explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, "PADDING_PRODUCERS_OK\n", tmp_path,
                         python_program_compiler, mode, explicit_owned_runtime, capfd)
