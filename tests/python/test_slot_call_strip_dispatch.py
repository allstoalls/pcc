"""Dynamic strip calls preserve bytes, ordinary dispatch and owning slots."""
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


PROGRAM = textwrap.dedent(r'''
    import gc
    events = []
    saved = [b'  \xffname\xfe/  ']
    marker = object()

    def dynamic(value):
        return value.strip(), value.lstrip(), value.rstrip(), value.rstrip(None)

    def explicit(value, chars):
        return value.strip(chars), value.lstrip(chars), value.rstrip(chars)

    def typed_bytes(value: bytes):
        return value.strip(), value.lstrip(), value.rstrip(), value.rstrip(None)

    def typed_bytearray(value: bytearray):
        return value.strip(), value.lstrip(), value.rstrip(), value.rstrip(None)

    def chars():
        events.append('chars')
        gc.collect()
        return marker

    class Other:
        @property
        def rstrip(self):
            events.append('lookup')
            gc.collect()
            return self.apply
        def apply(self, value):
            events.append('call')
            assert value is marker
            return marker

    class Broken:
        @property
        def rstrip(self):
            events.append('broken-lookup')
            raise ValueError('lookup-error')

    def invoke(value):
        return value.rstrip(chars())

    def receiver():
        events.append('receiver')
        gc.collect()
        return Other()

    def replace_source():
        events.append('replace')
        saved[0] = b'replacement'
        gc.collect()
        return b' /'

    def preserve_receiver():
        return saved[0].strip(replace_source())

    def main():
        raw = b'  \xffname\xfe/  '
        expected = (b'\xffname\xfe/', b'\xffname\xfe/  ', b'  \xffname\xfe/', b'  \xffname\xfe/')
        for result in (dynamic(raw), typed_bytes(raw)):
            assert result == expected
            for value in result:
                assert type(value).__name__ == 'bytes'
        for result in (dynamic(bytearray(raw)), typed_bytearray(bytearray(raw))):
            assert tuple(bytes(value) for value in result) == expected
            for value in result:
                assert type(value).__name__ == 'bytearray'
        expected_chars = (b'\xffname\xfe', b'\xffname\xfe/  ', b'  \xffname\xfe')
        assert explicit(raw, b' /') == expected_chars
        assert explicit(raw, bytearray(b' /')) == expected_chars
        assert dynamic('  name/  ') == ('name/', 'name/  ', '  name/', '  name/')
        assert explicit('  name/  ', ' /') == ('name', 'name/  ', '  name')
        for value, invalid in ((raw, ' /'), (raw, 12), ('name', b'x'), ('name', 12)):
            try:
                explicit(value, invalid)
            except TypeError:
                pass
            else:
                raise AssertionError('invalid strip chars accepted')
        assert invoke(receiver()) is marker
        assert events == ['receiver', 'lookup', 'chars', 'call']
        try:
            invoke(Broken())
        except ValueError as error:
            assert str(error) == 'lookup-error'
        else:
            raise AssertionError('lookup failure swallowed')
        assert events == ['receiver', 'lookup', 'chars', 'call', 'broken-lookup']
        assert preserve_receiver() == b'\xffname\xfe'
        assert saved[0] == b'replacement'
        assert events[-1] == 'replace'
        header = b'name.o/         0           0     0     100644  0         `\n'
        assert header[:16].rstrip().rstrip(b'/').decode('utf-8', 'surrogateescape') == 'name.o'
        assert b'\xffname/ '.rstrip().rstrip(b'/').decode('utf-8', 'surrogateescape') == '\udcffname'
        print('STRIP_DISPATCH_OK')
    main()
''')


def _assert_loaded_method_publication(text):
    """The generic arm calls the loaded method from its operands' roots, and
    the runtime publishes the result into the root passed last."""
    rows = re.findall(r"= call [^\n]*@py_obj_call_(?:vector_borrowed_roots|loaded_method_owned_roots)\(([^\n]*)\)", text)
    assert rows
    for row in rows:
        assert re.search(r"ptr %[\w.$]*(?:result|operand|output)[\w.$]*(?:, i64 1)?$", row), row


@pytest.mark.parametrize('method', ('strip', 'lstrip', 'rstrip'))
def test_strip_dynamic_routes_are_owned(method):
    # A dynamic receiver tests its type tag. Each family's helper serves only
    # chars its contract proves (None, or text of the receiver's own family:
    # text_method_contract); any other receiver loads its method.
    text = _emit('def probe(value):\n    return value.' + method + '()\n')
    for family in ('str', 'bytes'):
        _assert_immediate_publication(text, 'py_' + family + '_' + method)
    assert 'py_obj_type_tag' in text and 'py_obj_load_method' in text
    _assert_loaded_method_publication(text)
    text = _emit('def probe(value, chars: str):\n    return value.' + method + '(chars)\n')
    _assert_immediate_publication(text, 'py_str_' + method + '_chars')
    text = _emit('def probe(value: bytes, chars: bytes):\n    return value.' + method + '(chars)\n')
    _assert_immediate_publication(text, 'py_bytes_' + method + '_chars')


@pytest.mark.parametrize('method', ('strip', 'lstrip', 'rstrip'))
def test_strip_unproven_chars_binds_the_member(method):
    # The _chars helpers read chars as text without checking it. Untyped chars
    # binds the receiver's member, which raises CPython's TypeError for a
    # value of the wrong family; its result is published at once.
    body = _function(_emit('def probe(value, chars):\n    return value.' + method + '(chars)\n'))
    assert '_' + method + '_chars(' not in body
    _assert_loaded_method_publication(body)


def test_strip_program_reference(tmp_path):
    assert_reference_program(PROGRAM, 'STRIP_DISPATCH_OK\n', tmp_path)


def test_strip_helper_native_export_and_caller_signature():
    from tests.python.test_native_file_re_result_handoff import (
        test_regex_helper_native_exports_and_callers,
    )
    test_regex_helper_native_exports_and_callers(
        '_emit_owned_strip_method', ('self', 'expr'), (False, False),
    )


@pytest.mark.integration
@pytest.mark.parametrize('python_program_compiler', ('pcc0', 'pcc1'), indirect=True)
def test_strip_program_native(python_program_compiler, request,
                              explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params['python_program_compiler']
    assert_owned_program(PROGRAM, 'STRIP_DISPATCH_OK\n', tmp_path,
                         python_program_compiler, mode, explicit_owned_runtime, capfd)


EXACT_STRIP_PROGRAM = textwrap.dedent(r'''
    import gc

    class Fancy(str):
        pass

    class Override(str):
        def strip(self):
            return "override"

    def typed(value: str):
        return value.strip()

    def dynamic(value):
        return value.strip()

    def bound(value):
        method = getattr(value, "strip")
        return method()

    def fresh():
        return "".join(("ABC", "XYZ"))

    def main():
        plain = fresh()
        for trim in (typed, dynamic, bound, str.strip):
            assert trim(plain) is plain
            assert trim(" ABCXYZ\t") == plain
            assert trim(" \t ") == ""
            assert trim("αβ") == "αβ"
        fancy = Fancy(plain)
        a = dynamic(fancy)
        b = bound(fancy)
        c = str.strip(fancy)
        assert type(a) is str and type(b) is str and type(c) is str
        assert a == b == c == plain
        assert a is not b and b is not c and a is not c
        assert dynamic(Override(plain)) == "override"
        saved = typed(fresh())
        gc.collect()
        assert saved == plain
        print("EXACT_STRIP_OK")
    main()
''')


def test_exact_strip_reference(tmp_path):
    assert_reference_program(EXACT_STRIP_PROGRAM, 'EXACT_STRIP_OK\n', tmp_path)


@pytest.mark.integration
@pytest.mark.parametrize('python_program_compiler', ('pcc0', 'pcc1'), indirect=True)
def test_exact_strip_native(python_program_compiler, request,
                            explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params['python_program_compiler']
    assert_owned_program(EXACT_STRIP_PROGRAM, 'EXACT_STRIP_OK\n', tmp_path,
                         python_program_compiler, mode, explicit_owned_runtime, capfd)
