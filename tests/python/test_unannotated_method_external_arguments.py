"""Class-local calls cannot establish types of externally callable parameters."""
from __future__ import annotations

import textwrap

import pytest

from pcc.frontends.python.py_ast import ClassDef, DynType, For, FuncDef
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module
from tests.python.owned_regression_support import (
    assert_owned_program, assert_reference_program, explicit_owned_runtime,
)

PROGRAM = textwrap.dedent('''\
    class Receiver:
        def consume(self, items):
            out = []
            for item in items:
                out.append(item)
            return out

        def local(self):
            return self.consume([10, 20])

    class Child(Receiver):
        def from_subclass(self):
            return self.consume((3, 4))

    def main():
        obj = Receiver()
        assert obj.local() == [10, 20]
        assert obj.consume((1, 2, 3)) == [1, 2, 3]
        assert obj.consume(range(4, 6)) == [4, 5]
        alias = obj.consume
        assert alias('ab') == ['a', 'b']
        assert Child().from_subclass() == [3, 4]
        print('UNANNOTATED_METHOD_ARGUMENTS_OK')

    main()
''')
EXPECTED = 'UNANNOTATED_METHOD_ARGUMENTS_OK\n'


def test_class_local_call_is_not_an_argument_contract():
    module = infer_module(parse_and_lift(PROGRAM, 'fixture.py', 'fixture'))
    receiver = next(x for x in module.body if isinstance(x, ClassDef) and x.name == 'Receiver')
    consume = next(x for x in receiver.body if isinstance(x, FuncDef) and x.name == 'consume')
    assert isinstance(consume.args[1].annotation, DynType)
    loop = next(x for x in consume.body if isinstance(x, For))
    assert isinstance(loop.iter.ty, DynType)


def test_external_method_argument_reference(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


@pytest.mark.integration
@pytest.mark.parametrize('python_program_compiler', ('pcc0', 'pcc1'), indirect=True)
def test_external_method_arguments_native(python_program_compiler, request, explicit_owned_runtime,
                                          tmp_path, capfd):
    mode = request.node.callspec.params['python_program_compiler']
    assert_owned_program(PROGRAM, EXPECTED, tmp_path, python_program_compiler,
                         mode, explicit_owned_runtime, capfd)
