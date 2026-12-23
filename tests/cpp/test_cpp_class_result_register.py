"""AAPCS64 6.9: the address of a class result in memory is passed in x8.

N4659 [class.temporary]/3, Itanium C++ ABI 3.1.3.1. The two units below call
each other's functions. Each result notes its own address, so a copy or a
wrong register changes the value. Argument registers and stack arguments keep
their positions, because x8 is none of them.
"""
import subprocess

import pytest

from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE, REFERENCE_UNAVAILABLE, UNAVAILABLE, allocation_support
from tests.cpp.owned_execution import unit_ir

SHARED = '''
struct R {
    int v;
    const R *self;
    R(int x) : v(x), self(this) {}
    R(const R &o) : v(o.v + 1), self(this) {}
    ~R() {}
};
struct Big { long a, b, c; };
struct T {
    int k;
    T(int x) : k(x) {}
    R get(int a, Big b, double d) const;
    static R from(int a, int b, int c, int d, int e, int f, int g, int h, int i);
};
R make(int a, int b, int c, int d, int e, int f, int g, int h, int i);
R last(int n);
int use();
static int differs(const R &r, int v) { return r.v != v || r.self != &r; }
'''
FIRST = SHARED + '''
R T::get(int a, Big b, double d) const { R r(k + a + (int)(b.a + b.b + b.c) + (int)d); return r; }
R T::from(int a, int b, int c, int d, int e, int f, int g, int h, int i) {
    R r(a + b * 2 + c * 3 + d * 4 + e * 5 + f * 6 + g * 7 + h * 8 + i * 9);
    return r;
}
R last(int n) {
    if (n) return last(n - 1);
    return make(n, 1, 2, 3, 4, 5, 6, 7, 8);
}
int use() {
    R x = make(1, 2, 3, 4, 5, 6, 7, 8, 9);
    T t(5);
    Big b = {1, 2, 3};
    R y = t.get(4, b, 2.5);
    R z = T::from(1, 2, 3, 4, 5, 6, 7, 8, 9);
    return differs(x, 285) + differs(y, 17) + differs(z, 285) + differs(last(3), 240);
}
'''
SECOND = SHARED + '''
R make(int a, int b, int c, int d, int e, int f, int g, int h, int i) {
    R r(a + b * 2 + c * 3 + d * 4 + e * 5 + f * 6 + g * 7 + h * 8 + i * 9);
    return r;
}
int cpp_test_entry() {
    T t(5);
    Big b = {1, 2, 3};
    R y = t.get(4, b, 2.5);
    R z = T::from(1, 2, 3, 4, 5, 6, 7, 8, 9);
    R w = last(2);
    return 42 + differs(y, 17) + differs(z, 285) + differs(w, 240) + use() + make(0, 0, 0, 0, 0, 0, 0, 0, 0).v;
}
'''
TARGETS = ('arm64-apple-darwin', 'aarch64-unknown-linux-gnu')


@pytest.mark.parametrize('target', TARGETS)
def test_the_result_address_is_no_argument_register(target):
    from pcc.backend.self_backend_aarch64_darwin_abi import assign_abi_arg_regs
    from pcc.backend.self_backend_ir import TypeDesc
    pointer, word = TypeDesc('ptr'), TypeDesc('int', 32)
    address = TypeDesc('struct', name='%pcc.c.aarch64.result_address', fields=(pointer,))
    registers = assign_abi_arg_regs([address] + [word] * 9, linux=target.endswith('gnu'))
    assert registers == [('x8',)] + [('w%d' % n,) for n in range(8)] + [()]
    # A record of the program with the same member is an ordinary argument.
    assert assign_abi_arg_regs([TypeDesc('struct', name='%other', fields=(pointer,))]) == [('x0',)]


@pytest.mark.parametrize('target,marked', [(target, True) for target in TARGETS] + [('x86_64-unknown-linux-gnu', False)])
def test_only_aarch64_marks_the_result_address(target, marked):
    ir = unit_ir(preprocess_cpp(FIRST, target_triple=target, source_name='first.cpp'), target)
    assert ('%pcc.c.aarch64.result_address' in ir) is marked


@pytest.mark.parametrize('owned', ((0, 1), (0,), (1,)), ids=('both', 'callee-and-caller', 'caller-and-callee'))
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or REFERENCE_UNAVAILABLE)
def test_units_of_two_compilers_exchange_class_results(owned, tmp_path):
    from pcc.backend.owned_object_emit import emit_owned_object
    target, objects = TARGETS[0], []
    support = []
    for index, source in enumerate((FIRST, SECOND)):
        path = tmp_path / ('unit%d.o' % index)
        if index in owned:
            ir = unit_ir(preprocess_cpp(source, target_triple=target, source_name='unit.cpp'), target)
            path.write_bytes(emit_owned_object(ir, target))
            support = support or allocation_support(ir)
        else:
            (tmp_path / 'unit.cpp').write_text(source)
            subprocess.run([REFERENCE, '-std=c++17', '-O1', '-c', '-o', str(path), str(tmp_path / 'unit.cpp')],
                           check=True, capture_output=True, timeout=120)
        objects.append(str(path))
    for index, ir in enumerate(support):
        path = tmp_path / ('support%d.o' % index)
        path.write_bytes(emit_owned_object(ir, target))
        objects.append(str(path))
    (tmp_path / 'main.cpp').write_text('int cpp_test_entry(); int main() { return cpp_test_entry(); }\n')
    subprocess.run([REFERENCE, '-o', str(tmp_path / 'program'), str(tmp_path / 'main.cpp'), *objects],
                   check=True, capture_output=True, timeout=120)
    assert subprocess.run([str(tmp_path / 'program')], timeout=10).returncode == 42
