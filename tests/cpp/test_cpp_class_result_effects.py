"""Calls and results beside live automatic objects.

These functions follow the rule of every other function: each normal path
runs the destructors, and an exception that a call lets out is not modeled.
"""
import pytest
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp import CppParser

COMMON = ('int state=0; int unknown();'
          'struct Guard{Guard(){state=1;} ~Guard(){state=2;}};'
          'struct H{int n;H(int v):n(v){} H(const H&h):n(h.n){}};')


@pytest.mark.parametrize('source', [
    'H make(){Guard g;return H(42);}',
    'H make(){unknown();return H(42);}',
    'H make(int flag){Guard g;if(flag)return H(42);return H(43);}',
    'H make(const H* p){Guard g;return *p;}',
    'H make(){Guard g;unknown();return H(42);}',
    'H make(){unknown();Guard g;return H(42);}',
    'H make(){Guard g;return H(unknown());}',
    'H make(){Guard g;if(unknown())return H(42);return H(43);}',
    'H make(){Guard g;while(unknown()){}return H(42);}',
    'H make(){int n=unknown();Guard g;return H(n);}',
    'H other(); H make(){Guard g;return other();}',
    'struct D{int n;D(int v=unknown()):n(v){}D(const D&d):n(d.n){}};D make(){Guard g;return D();}',
])
def test_local_objects_are_destroyed_after_the_result_is_built(source):
    tree = CppParser('x86_64-unknown-linux-gnu').parse(COMMON + source)
    make, = [item for item in tree.ext if isinstance(item, c_ast.FuncDef) and 'make' in item.decl.name]
    returns, guards, pending = 0, 0, [make.body]
    while pending:
        node = pending.pop()
        returns += isinstance(node, c_ast.Return)
        guards += (isinstance(node, c_ast.FuncCall) and isinstance(node.name, c_ast.ID)
                   and node.name.name == '_ZN5GuardD1Ev')
        pending.extend(child for _, child in node.children())
    # One for each return, and the unreachable one at the end of the block.
    assert guards == (returns + 1 if 'Guard g' in source else 0)
