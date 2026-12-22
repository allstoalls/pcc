"""Construction and destruction of class members, in the order of declaration.

N4659 [class.base.init]/7,9,12,13, [class.ctor]/10, [class.dtor]/9,
[dcl.fct.default], [except.ctor]/3:
https://timsong-cpp.github.io/cppwp/n4659/class.base.init
https://timsong-cpp.github.io/cppwp/n4659/class.ctor
https://timsong-cpp.github.io/cppwp/n4659/class.dtor
https://timsong-cpp.github.io/cppwp/n4659/except.ctor

EFFECTS are constructors with a call that may throw after a member with a
destructor is complete: they destroy the member then. test_cpp_exceptions.py
runs such programs.
"""

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.owned_execution import compile_host_cpp, functions_with_cleanups
from tests.cpp.test_cpp_member_destruction import ORIGINAL_MEMBER_C1
from tests.cpp.test_cpp_owned_execution import owned_only


MEMBER = ('int trace=0;struct M{int n;M(int n):n(n){trace=trace*10+n;}'
          '~M(){trace=trace*10+n+5;}};')


def observed(definition, body, expected):
    return MEMBER + definition + 'int cpp_test_entry(){' + body + (
        'if(trace!=' + str(expected) + ')return 1;return 42;}')


SINGLE_PROGRAMS = (
    ('one-member', ORIGINAL_MEMBER_C1 +
     'int cpp_test_entry(){O o;return 42;}'),
    ('construction-and-destruction-declaration-order', observed(
        'struct O{M first;M last;O():last(2),first(1){trace=trace*10+3;}'
        '~O(){trace=trace*10+4;}};', '{O o;if(trace!=123)return 1;}', 123476)),
    ('constructor-return-retains-members', observed(
        'struct O{M first;M last;O():first(1),last(2){trace=trace*10+3;return;}'
        '~O(){trace=trace*10+4;}};', '{O o;if(trace!=123)return 1;}', 123476)),
    ('nested-constructor-return-retains-members', observed(
        'struct O{M first;M last;O():first(1),last(2){while(true){int n=3;'
        'trace=trace*10+n;return;}}~O(){trace=trace*10+4;}};',
        '{O o;if(trace!=123)return 1;}', 123476)),
    ('members-of-members', observed(
        'struct Middle{M first;M last;Middle():first(1),last(2){trace=trace*10+3;}'
        '~Middle(){trace=trace*10+4;}};'
        'struct O{Middle middle;M tail;O():tail(3),middle(){trace=trace*10+5;}'
        '~O(){trace=trace*10+6;}};', '{O o;}', 1233568476)),
    ('const-class-members-retain-real-c1-d1', observed(
        'struct O{const M first;const M last;O():first(1),last(2){trace=trace*10+3;}'
        '~O(){trace=trace*10+4;}};', '{O o;}', 123476)),
    ('member-argument-side-effects-follow-declaration-order', observed(
        'int next=0;struct O{M first;int middle;M last;'
        'O():last(2),middle(++next),first(++next){trace=trace*10+3;}'
        '~O(){trace=trace*10+4;}};', '{O o;if(next!=2||o.middle!=2)return 1;}', 123476)),
    ('omitted-and-empty-member-initializers',
     'int trace=0;struct M{int n;M(int n=21):n(n){}~M(){trace+=n;}};'
     'struct O{M first;M last;O():last(){}~O(){}};'
     'int cpp_test_entry(){{O o;}return trace;}'),
    ('member-address-is-not-a-temporary-copy',
     'int trace=0;struct M{M*self;int n;M(int n):self(this),n(n){}'
     '~M(){if(self==this)trace+=n;}};struct O{M first;M last;O():first(20),last(22){}~O(){}};'
     'int cpp_test_entry(){{O o;}return trace;}'),
    ('copied-member',
     'int trace=0;struct M{int n;M(int n):n(n){}M(const M&other):n(other.n+1){}~M(){trace+=n;}};'
     'struct O{M member;O(int n):member(n){}O(const O&other):member(other.member){}~O(){}};'
     'int cpp_test_entry(){{O first(41);O second(first);}if(trace!=83)return 1;return 42;}'),
    ('selected-overload',
     'int trace=0;void effect(){}struct M{int n;M(int n):n(n){}'
     'M(long n):n(1){effect();}~M(){trace+=n;}};'
     'struct O{M member;O():member(42){}~O(){}};int cpp_test_entry(){{O o;}return trace;}'),
    ('unevaluated-argument',
     'int trace=0;int effect();struct M{int n;M(int n):n(n){}~M(){trace+=n;}};'
     'struct O{M member;O():member(sizeof(effect())){}~O(){}};'
     'int cpp_test_entry(){{O o;}return trace+38;}'),
    ('out-of-line-c1-d1-bodies-before-use',
     'int trace=0;struct M{int n;M(int);~M();};M::M(int n):n(n){}M::~M(){trace+=n;}'
     'struct O{M member;O(int);~O();};O::O(int n):member(n){}O::~O(){}'
     'int cpp_test_entry(){{O o(42);}return trace;}'),
    ('list-initialized-object',
     'int trace=0;struct M{int n;M(int n):n(n){}~M(){trace+=n;}};'
     'struct O{M member;O(int n):member(n){}~O(){}};int cpp_test_entry(){{O o{42};}return trace;}'),
    ('private-enclosing-c1-d1-inside-own-method',
     'int trace=0;struct M{int n;M(int n):n(n){}~M(){trace+=n;}};'
     'class O{M member;O():member(42){}~O(){}public:static void work(){O o;}};'
     'int cpp_test_entry(){O::work();return trace;}'),
)
PROGRAMS = tuple((name, ((name + '.cpp', source),)) for name, source in SINGLE_PROGRAMS)

DECLARATION_CONTROLS = (
    ('no-construction-does-not-require-c1-body', 'struct M{M();~M();};struct O{M member;O();~O();};'),
    ('no-construction-does-not-check-private-member-d1',
     'class M{~M();public:M();};struct O{M member;O();~O();};'),
)

INVALID = (
    ('private-member-d1-even-in-closed-constructor',
     'class M{~M();public:M(){}};struct O{M member;O(){}~O();};', 'cpp.member-access'),
    ('protected-member-d1-even-in-closed-constructor',
     'class M{protected:~M();public:M(){}};struct O{M member;O(){}~O();};', 'cpp.member-access'),
    ('private-selected-member-c1',
     'class M{M(){}public:~M(){}};struct O{M member;O(){}~O(){}};', 'cpp.member-access'),
    ('constructor-return-expression-remains-invalid',
     'struct M{M(){}~M(){}};struct O{M member;O(){return 1;}~O(){}};', 'cpp.constructor-return-value'),
)

CLOSED_MEMBER = 'struct M{M(int n=1){}~M(){}};'
CLOSED_OWNER = CLOSED_MEMBER + 'struct O{M member;O(int n):member(n){}~O(){}};'
ORIGINAL_OWNER_PLACEMENT = (
    'using Size=decltype(sizeof(0));void*operator new(Size,void*)noexcept;' + CLOSED_OWNER +
    'void f(O*p){new(p) O(1);}'
)
# The third column says whether O's constructor destroys a complete member on
# the way out. A member whose own construction or arguments fail needs nothing.
EFFECTS = (
    ('member-constructor-body', 'void effect();struct M{M(){effect();}~M(){}};struct O{M member;O(){}~O(){}};', False),
    ('member-constructor-of-another-unit', 'struct M{M();~M(){}};struct O{M member;O(){}~O(){}};', False),
    ('member-constructor-defined-later', 'struct M{M();~M(){}};struct O{M member;O(){}~O(){}};M::M(){}', False),
    ('member-argument', 'int effect();' + CLOSED_MEMBER + 'struct O{M member;O():member(effect()){}~O(){}};', False),
    ('member-default-argument', 'int effect();struct M{M(int n=effect()){}~M(){}};struct O{M member;O(){}~O(){}};', False),
    ('default-argument-of-the-second-member', 'int effect();struct M{M(int n=effect()){}~M(){}};'
     'struct O{M first;M last;O():first(1){}~O(){}};', True),
    ('default-argument-of-a-call-in-an-argument', 'int effect();int use(int n=effect());' + CLOSED_MEMBER +
     'struct O{M member;O():member(use()){}~O(){}};', False),
    ('scalar-initializer-after-a-member', 'int effect();' + CLOSED_MEMBER +
     'struct O{M member;int n;O():n(effect()){}~O(){}};', True),
    ('constructor-of-a-later-trivial-member', 'void effect();' + CLOSED_MEMBER +
     'struct T{T(){effect();}};struct O{M first;T last;O(){}~O(){}};', True),
    ('default-argument-of-a-later-trivial-member', 'int effect();' + CLOSED_MEMBER +
     'struct T{T(int n=effect()){}};struct O{M first;T last;O(){}~O(){}};', True),
    ('call-in-the-body', 'void effect(){}' + CLOSED_MEMBER + 'struct O{M member;O(){effect();}~O(){}};', True),
    ('unreachable-call-in-the-body', 'void effect();' + CLOSED_MEMBER +
     'struct O{M member;O(){if(false)effect();}~O(){}};', True),
    ('constructor-of-a-local', 'struct Local{Local(){}};' + CLOSED_MEMBER +
     'struct O{M member;O(){Local local;}~O(){}};', True),
    ('destructor-of-a-local-is-noexcept', 'struct Local{~Local(){}};' + CLOSED_MEMBER +
     'struct O{M member;O(){Local local;}~O(){}};', False),
    ('selected-overload', 'void effect();struct M{M(int){}M(long){effect();}~M(){}};long n=1;'
     'struct O{M member;O():member(n){}~O(){}};', False),
    ('scalar-default-member-initializer',
     'int effect();struct M{int n=effect();M(){}~M(){}};struct O{M first;M member;O(){}~O(){}};', True),
)
# Only the argument may fail; O itself is not complete then.
OBJECTS = (
    ('constructor-of-another-unit', CLOSED_MEMBER + 'struct O{M member;O();~O();};void f(){O o;}'),
    ('argument', 'int effect();' + CLOSED_OWNER + 'void f(){O o(effect());}'),
    ('list-argument', 'int effect();' + CLOSED_OWNER + 'void f(){O o{effect()};}'),
    ('default-argument', 'int effect();' + CLOSED_MEMBER +
     'struct O{M member;O(int n=effect()):member(n){}~O(){}};void f(){O o;}'),
)

RETAINED_BOUNDARIES = (
    ('implicit-destructor-of-the-class', CLOSED_MEMBER + 'struct O{M member;O(){}};',
     'cpp.unsupported.destructor-subobjects'),
    ('implicit-destructor-of-a-member', CLOSED_MEMBER + 'struct Middle{M member;};struct O{Middle member;O(){}~O(){}};',
     'cpp.unsupported.destructor-subobjects'),
    ('braced-member-c1-keeps-list-boundary', CLOSED_MEMBER +
     'struct O{M member;O():member{1}{}~O(){}};', 'cpp.unsupported.constructor-list-initialization'),
    ('member-array-keeps-element-lifetime-boundary', CLOSED_MEMBER +
     'struct O{M members[2];O(){}~O(){}};', 'cpp.unsupported.class-array-members'),
)


@pytest.mark.parametrize('name,units', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_closed_member_construction_original_artifacts_are_stable(owned_only, name, units):
    assert compile_host_cpp(units) == compile_host_cpp(units)


@pytest.mark.parametrize('name,source', DECLARATION_CONTROLS, ids=[row[0] for row in DECLARATION_CONTROLS])
def test_declarations_need_no_bodies_or_access_to_destructors(name, source):
    CppParser().parse(source)


@pytest.mark.parametrize('name,source,code', INVALID, ids=[row[0] for row in INVALID])
def test_invalid_closed_member_construction_stops_before_emission(name, source, code, monkeypatch):
    from pcc.backend import owned_object_emit

    def forbidden(*args, **kwargs):
        raise AssertionError('invalid member construction reached emission')

    monkeypatch.setattr(owned_object_emit, 'emit_owned_object', forbidden)
    with pytest.raises(CppDiagnostic) as error:
        compile_host_cpp(((name + '.cpp', source),))
    assert error.value.code == code


@pytest.mark.parametrize('name,source,destroys', EFFECTS, ids=[row[0] for row in EFFECTS])
def test_constructor_destroys_complete_members_on_an_exception(name, source, destroys):
    assert functions_with_cleanups(source + 'void f(){O o;}') == ({'_ZN1OC1Ev'} if destroys else set())


@pytest.mark.parametrize('name,source', OBJECTS, ids=[row[0] for row in OBJECTS])
def test_object_that_was_not_constructed_is_not_destroyed(name, source):
    assert functions_with_cleanups(source) == set()


@pytest.mark.parametrize('name,source,code', RETAINED_BOUNDARIES, ids=[row[0] for row in RETAINED_BOUNDARIES])
def test_other_lifetimes_name_their_boundary(name, source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser().parse(source)
    assert error.value.code == code
