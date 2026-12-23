"""Calls and results beside live automatic objects.

These functions follow the rule of every other function: each normal path runs
the destructors, and so does an exception that a call lets out.
"""
import re

import pytest

from tests.cpp.owned_execution import unit_ir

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
    text = unit_ir(COMMON + source)
    body = re.search(r'\ndefine [^\n]*@_Z4make.*?\n}', text, re.S)[0]
    returns = len(re.findall('return', source.split('make(')[1]))
    # Each normal exit destroys the guard, and so does the landing of the calls after its construction.
    assert body.count('@_ZN5GuardD1Ev') == (returns + 1 if 'Guard g' in source else 0)
    assert ('@__pcc_cxx_resume' in body) == ('Guard g' in source)
