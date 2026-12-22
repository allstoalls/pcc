"""Closures, Fn-family bounds and the core methods that take them.

https://doc.rust-lang.org/reference/expressions/closure-expr.html
https://doc.rust-lang.org/reference/types/closure.html
https://doc.rust-lang.org/core/option/enum.Option.html#method.map
Captures are loans that PCC does not check itself, so a matching actual rustc
check admits these programs. PCC derives the types and the captures and lowers
them with owned tools (pcc/frontends/rust/closures.py); the values below are
those of the same program built by rustc.
"""
import shutil
import subprocess
import sys

import pytest

from pcc.frontends.rust import RustError, compile_rust
from pcc.frontends.rust.semantics import Checker
from pcc.frontends.rust.syntax import Parser
from tests.rust.certification_support import actual_check_prerequisite, certify_source, darwin_check_prerequisite
from tests.rust.str_execution import UNAVAILABLE, run_owned_u64_function, run_rustc_str_function

# The spelling of the host target that a rustc check records.
CHECK_TARGET = 'aarch64-apple-darwin' if sys.platform == 'darwin' else 'x86_64-unknown-linux-gnu'
NO_CHECK = darwin_check_prerequisite() if sys.platform == 'darwin' else actual_check_prerequisite()

# (name, source, value of answer())
PROGRAMS = (
    ('shared-capture', 'pub fn answer() -> u64 { let a = 5u64; let f = |x: u64| a + x; f(3) * 10 + f(a) }', 90),
    ('mutable-capture', 'pub fn answer() -> u64 { let mut n = 0u64; { let mut add = |x: u64| { n += x; }; add(1); add(2); add(3); } n }', 6),
    ('move-copies-the-capture', 'pub fn answer() -> u64 { let mut n = 4u64; let mut f = move |x: u64| { n += x; n }; f(1); n = n * 10 + f(0); n }', 45),
    ('returning-from-a-closure', 'pub fn answer() -> u64 { let f = |x: u64| { if x > 3 { return 1u64; } 2 }; f(1) * 10 + f(9) }', 21),
    ('parameter-patterns', 'pub fn answer() -> u64 { let f = |(a, b): (u64, u64), _: u32| a * b; f((3, 4), 1) }', 12),
    ('reference-parameter', 'pub fn answer() -> u64 { let a = 4u64; let f = |x: &u64| *x + 1; f(&a) }', 5),
    ('nested', 'fn twice<F: FnMut(u64)>(mut f: F) { f(1); f(2); } pub fn answer() -> u64 { let mut n = 0u64; twice(|x| twice(|y| n += x * 10 + y)); n }', 66),
    ('fn-family-by-value-and-by-reference', '''
fn once<F: FnOnce(u64) -> u64>(f: F) -> u64 { f(1) }
fn many<F: FnMut(u64) -> u64>(f: &mut F) -> u64 { f(2) + once(&mut *f) }
fn shared<F: Fn(u64) -> u64>(f: &F) -> u64 { f(3) + once(f) }
pub fn answer() -> u64 {
    let mut c = 0;
    let mut f = |x: u64| { c += x; x };
    let a = many(&mut f);
    let g = |x: u64| x * 2;
    a * 100 + shared(&g) * 10 + c
}
''', 383),
    ('once-moves-a-capture-out', '''
struct B { v: u64 }
fn eat(b: B) -> u64 { b.v }
fn once<F: FnOnce() -> u64>(f: F) -> u64 { f() }
pub fn answer() -> u64 { let b = B { v: 8 }; let c = B { v: 9 }; once(move || eat(b)) * 10 + once(|| eat(c)) }
''', 89),
    ('field-of-self', '''
struct S { v: u64, w: u64 }
impl S { fn go(&mut self) -> u64 { let k = 2; { let mut f = |x: u64| { self.v += x * k; }; f(1); f(2); } self.v * 10 + self.w } }
pub fn answer() -> u64 { let mut s = S { v: 1, w: 2 }; s.go() }
''', 72),
    # A closure that only reads or writes through a reference holds the
    # reference's value, not the local that holds it.
    ('reassigned-reference', 'pub fn answer() -> u64 { let a = 5u64; let b = 50u64; let mut r = &a; let c = || *r + 10; r = &b; c() * 100 + *r }', 1550),
    ('reference-out-of-scope', 'pub fn answer() -> u64 { let mut a = 5u64; let mut c = { let r = &mut a; || { *r += 5; *r } }; c() + c() }', 25),
    ('reference-assigned-inside', 'pub fn answer() -> u64 { let a = 5u64; let b = 7u64; let mut r = &a; { let mut c = || { r = &b; }; c(); } *r }', 7),
    ('instances', 'fn mk<T: Copy>(x: T) -> T { let f = || x; f() } pub fn answer() -> u64 { mk(3u64) * 10 + mk(4u32) as u64 }', 34),
    ('in-a-default-method', '''
trait Tr { fn v(&self) -> u64; fn g(&self) -> u64 { let f = |x: u64| x + self.v(); f(1) } }
struct A; struct B;
impl Tr for A { fn v(&self) -> u64 { 1 } }
impl Tr for B { fn v(&self) -> u64 { 20 } }
pub fn answer() -> u64 { let a = A; let b = B; a.g() * 100 + b.g() }
''', 221),
    ('option-map', '''
fn or(x: Option<u64>, other: u64) -> u64 { match x { Some(x) => x, None => other } }
pub fn answer() -> u64 { let k = 5u64; let a: Option<u64> = Some(2); let b: Option<u64> = None; or(a.map(|x| x * k), 100) + or(b.map(|x| x * k), 1000) }
''', 1010),
    ('result-map-and-map-err', '''
fn go(r: Result<u64, u32>) -> Result<bool, u64> { r.map(|x| x > 1).map_err(|e| e as u64 * 2) }
pub fn answer() -> u64 {
    let a = match go(Ok(4)) { Ok(x) => if x { 5 } else { 6 }, Err(e) => 0 };
    let b = match go(Err(7)) { Ok(x) => 0, Err(e) => e };
    a * 100 + b
}
''', 514),
    ('as-ref', '''
struct W { v: Option<u64> }
impl W { fn get(&self) -> Option<&u64> { self.v.as_ref() } }
pub fn answer() -> u64 {
    let w = W { v: Some(42) };
    let e = W { v: None };
    let a = match w.get() { Some(x) => *x, None => 0 };
    let b = match e.get() { Some(x) => *x, None => 1 };
    let c = match w.get().map(|x| *x + 1) { Some(x) => x, None => 0 };
    a * 1000 + b * 100 + c
}
''', 42143),
    ('as-mut', '''
pub fn answer() -> u64 {
    let mut r: Result<u64, u32> = Ok(4);
    match r.as_mut() { Ok(x) => { *x += 5; } Err(e) => { *e = 1; } }
    match r { Ok(x) => x, Err(e) => 0 }
}
''', 9),
    ('adapter-over-a-local-iterator', '''
trait It {
    fn next(&mut self) -> Option<u64>;
    fn find<F: FnMut(u64) -> bool>(&mut self, mut f: F) -> Option<u64> { while let Some(x) = self.next() { if f(x) { return Some(x); } } None }
}
struct C { n: u64 }
impl It for C { fn next(&mut self) -> Option<u64> { self.n += 1; if self.n > 10 { None } else { Some(self.n) } } }
struct Skip<I, F> { it: I, f: F }
impl<I: It, F: FnMut(u64) -> bool> It for Skip<I, F> {
    fn next(&mut self) -> Option<u64> { let f = &mut self.f; self.it.find(|i| !f(i)).map(|x| x * 10) }
}
pub fn answer() -> u64 {
    let mut calls = 0;
    let first = { let mut s = Skip { it: C { n: 0 }, f: |x: u64| { calls += 1; x <= 5 } }; match s.next() { Some(x) => x, None => 0 } };
    first + calls
}
''', 66),
    ('standard-iterator', '''
struct C { n: u64 }
impl Iterator for C { type Item = u64; fn next(&mut self) -> Option<u64> { if self.n == 0 { None } else { self.n -= 1; Some(self.n) } } }
struct M<I, F> { it: I, f: F }
impl<B, I: Iterator, F: FnMut(I::Item) -> B> Iterator for M<I, F> { type Item = B; fn next(&mut self) -> Option<B> { self.it.next().map(&mut self.f) } }
fn sum<I: Iterator<Item = u64>>(mut i: I) -> u64 { let mut s = 0; while let Some(x) = i.next() { s += x; } s }
pub fn answer() -> u64 { let k = 3; let m = M { it: C { n: 5 }, f: |x| x * k }; let h = m.size_hint(); sum(m) + h.0 as u64 }
''', 30),
)


@pytest.mark.integration
@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or NO_CHECK)
@pytest.mark.parametrize('name,source,expected', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_checked_closure_programs_run_with_owned_tools(name, source, expected, tmp_path, monkeypatch):
    checked = certify_source(source, tmp_path / 'check', target_triple=CHECK_TARGET)
    assert run_owned_u64_function(source, 'answer', tmp_path, monkeypatch, target_triple=CHECK_TARGET,
                                  rustc_check=checked) == expected


@pytest.mark.integration
@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or (None if shutil.which('rustc') else
                                                  'development-only rustc is not installed'))
@pytest.mark.parametrize('name,source,expected', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_rustc_builds_give_the_same_values(name, source, expected, tmp_path):
    raw = run_rustc_str_function(source, 'answer', tmp_path, output='&{call}.to_le_bytes()')
    assert int.from_bytes(raw, 'little') == expected


def analyze(source):
    """What PCC derives when a check owns the loans; nothing is lowered."""
    parser = Parser(source)
    functions = parser.parse()
    checker = Checker(functions, parser.records, parser.enums, parser.implementations, parser.traits,
                      externally_checked=True, pointer_bits=64, crate_policy=parser.crate_policy)
    checker.check()
    return checker


R = 'struct R { v: u64, w: u64 } fn eat(r: R) {} '


@pytest.mark.parametrize('source,captures,once', [
    ('fn f() { let a = 1u64; let c = || a + 1; }', {'a': 'shared'}, False),
    ('fn f() { let mut a = 1u64; let c = || { a += 1; }; }', {'a': 'mutable'}, False),
    ('fn f() { let a = 1u64; let c = move || a + 1; }', {'a': 'move'}, False),
    (R + 'fn f(r: R) { let c = || eat(r); }', {'r': 'move'}, True),
    (R + 'fn f(r: R) { let c = || r.v + 1; }', {'r': 'shared'}, False),
    (R + 'fn f(mut r: R) { let c = || { r.v = 1; }; }', {'r': 'mutable'}, False),
    (R + 'fn f(r: &R) { let c = || r.v + 1; }', {'r': 'shared'}, False),
    (R + 'fn f(r: &mut R) { let c = || { r.v = 1; }; }', {'r': 'reborrow'}, False),
    (R + 'fn f(r: &mut R) { let c = || r.w; }', {'r': 'shared'}, False),
    ('fn f() { let a = 1u64; let b = 2u64; let c = |a: u64| { let b = a; b }; }', {}, False),
    ('fn f() { let mut a = 1u64; let b = 2u64; let c = || { let mut d = || { a += b; }; d(); }; }',
     {'a': 'mutable', 'b': 'shared'}, False),
])
def test_captures_follow_the_uses_in_the_body(source, captures, once):
    closure = max(analyze(source).closures.values(), key=lambda closure: closure.type.identity)
    assert {binding.name: mode for binding, mode in closure.captures} == captures
    assert closure.once is once


@pytest.mark.parametrize('source,message', [
    ('fn g<F: Fn(u64) -> u64>(f: F) {} fn f() { g(|x, y| x); }', r'rustc E0593'),
    ('fn g<F: Fn(u64) -> u64>(f: F) {} fn f() { g(|x| x > 1); }', 'type mismatch'),
    ('fn g<F: Fn(u64) -> u64>(f: F) {} fn f() { g(3u64); }', r'rustc E0277'),
    ('fn g<F: Fn(u64)>(f: F) { f(); }', r'rustc E0057'),
    ('fn g<F: FnMut(u64) + Fn(u64)>(f: F) {}', 'several Fn-family bounds on one type parameter are not implemented'),
    ("struct S<'a> { r: &'a u64 } fn f(s: S) { let c = || *s.r + 1; }", 'needs place captures, which are not implemented'),
    ('fn f(x: u64) { x(1); }', r'rustc E0618'),
])
def test_invalid_and_unsupported_closure_uses_are_rejected(source, message):
    with pytest.raises(RustError, match=message):
        analyze(source)


@pytest.mark.parametrize('source,message', [
    ('fn f() { let c = || 1; }', 'closure captures need owned loans of the enclosing locals'),
    ('fn f<F: Fn()>(f: F) {}', 'standard Fn-family closure-trait obligations need closure captures as owned loans'),
    ('fn f(o: Option<u64>) { o.as_ref(); }', "as_ref returns a loan of its receiver's payload"),
    ('fn f(o: Option<u64>) { o.map(f); }', r'rustc E0599'),
])
def test_closures_need_a_matching_external_check(source, message, monkeypatch):
    monkeypatch.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('owned admission ran a tool'))
    with pytest.raises(RustError, match=message):
        compile_rust(source, experimental_rustc_checked=True)


# (operand type, left, right, saturating_add, saturating_sub)
SATURATING = (
    ('u64', '3', '5', 8, 0), ('u64', '18446744073709551615', '1', 2**64 - 1, 2**64 - 2), ('u8', '200', '100', 255, 100),
    ('u32', '0', '4294967295', 2**32 - 1, 0), ('usize', '7', '7', 14, 0),
    ('i32', '2147483647', '1', 2**31 - 1, 2**31 - 2), ('i32', '-2147483648', '1', -2**31 + 1, -2**31),
    ('i32', '-2147483648', '-2147483648', -2**31, 0), ('i32', '0', '-2147483648', -2**31, 2**31 - 1),
    ('i64', '-9223372036854775808', '1', -2**63 + 1, -2**63), ('i64', '5', '-7', -2, 12),
)


@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_saturating_operations_stop_at_the_type_bounds(tmp_path, monkeypatch):
    # Owned admission: no reference and no closure is involved.
    checks = []
    for index, (ty, left, right, total, difference) in enumerate(SATURATING):
        checks.append(f'fn a{index}(x: {ty}, y: {ty}) -> bool {{ x.saturating_add(y) == {total} && x.saturating_sub(y) == {difference} }}')
    calls = ' '.join(f'if a{index}({left}, {right}) {{ passed += 1; }}'
                     for index, (_, left, right, _, _) in enumerate(SATURATING))
    source = ' '.join(checks) + f' pub fn answer() -> u64 {{ let mut passed = 0; {calls} passed }}'
    assert run_owned_u64_function(source, 'answer', tmp_path, monkeypatch) == len(SATURATING)
