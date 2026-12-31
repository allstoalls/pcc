"""``__builtin_pcc_pointer_slot``: the address of the stored pointer that an expression reads.

A collector's traversal needs the slot that holds a pointer. ``Py_VISIT`` of
``Python.h`` gets one that is written with casts, ``(PyObject *)Py_TYPE(o)``.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import UNAVAILABLE, run_owned_cpp

DECLARATIONS = '''
struct Object { long n; };
struct Type { Object base; };
static Type types[2];
static Type *held = &types[0];
static Type **slot_of(Object *o) { return o ? &held : 0; }
struct Holder { Type *field; Object *items[3]; };
'''
PROGRAM = DECLARATIONS + '''
#define VISIT(op) do { \\
    Object **slot = (Object **)__builtin_pcc_pointer_slot(op); \\
    if (*slot) *slot = (Object *)&types[1]; \\
} while (0)
int cpp_test_entry() {
  Object o = {3};
  VISIT((Object *)(*slot_of(&o)));
  if (held != &types[1]) return 1;
  Holder h = {&types[0], {0, (Object *)&types[0], 0}}, *p = &h;
  VISIT(p->field);
  if (h.field != &types[1]) return 2;
  VISIT(((Object *)(void *)h.items[1]));
  if (h.items[1] != (Object *)&types[1]) return 3;
  VISIT(h.items[0]);
  if (h.items[0]) return 4;
  Object *local = &o, *&alias = local;
  VISIT(alias);
  if (local != (Object *)&types[1]) return 5;
#if !__has_builtin(__builtin_pcc_pointer_slot)
  return 6;
#endif
  return 0;
}
'''
REFUSED = (
    ('the address of an object', 'void *f(Object *o) { return __builtin_pcc_pointer_slot(&o->n); }', 'cpp.not-lvalue'),
    ('the result of a call', 'Object *g(); void *f() { return __builtin_pcc_pointer_slot((void *)g()); }', 'cpp.not-lvalue'),
    ('an integer', 'void *f(Object *o) { return __builtin_pcc_pointer_slot(o->n); }', 'cpp.not-lvalue'),
    ('two operands', 'void *f(Object *o) { return __builtin_pcc_pointer_slot(o, o); }', 'cpp.no-matching-function'),
)


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_the_stored_pointer_can_be_rewritten(tmp_path, monkeypatch):
    source = preprocess_cpp(PROGRAM, target_triple='arm64-apple-darwin', source_name='unit.cpp', cpp_args=['-std=c++17'])
    assert run_owned_cpp([('unit.cpp', source)], tmp_path, monkeypatch) == 0


@pytest.mark.parametrize('source, code', [row[1:] for row in REFUSED], ids=[row[0] for row in REFUSED])
def test_a_value_has_no_slot(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser('arm64-apple-darwin').parse(DECLARATIONS + source, 'unit.cpp')
    assert error.value.code == code
