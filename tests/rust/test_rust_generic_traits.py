"""Generic traits, generic and blanket implementations, and their coherence.

https://doc.rust-lang.org/reference/items/implementations.html
https://doc.rust-lang.org/reference/items/traits.html#generic-traits
https://doc.rust-lang.org/reference/items/associated-items.html#associated-types
https://doc.rust-lang.org/reference/expressions/method-call-expr.html
PCC selects an implementation by matching its header and proving its bounds
(pcc/frontends/rust/trait_solver.py). Overlap is rejected where it is declared,
so no program depends on an order between implementations. Every program here
is compiled, linked and run with owned tools and no rustc; a development rustc,
where installed, must give the same results and the same verdicts.
"""
import re
import shutil
import subprocess
import sys

import pytest

from pcc.frontends.rust import RustError, compile_rust
from tests.rust.certification_support import actual_check_prerequisite, certify_source, darwin_check_prerequisite
from tests.rust.str_execution import UNAVAILABLE, run_owned_u64_function, run_rustc_str_function

# The spelling of the host target that a rustc check records.
CHECK_TARGET = 'aarch64-apple-darwin' if sys.platform == 'darwin' else 'x86_64-unknown-linux-gnu'
NO_CHECK = darwin_check_prerequisite() if sys.platform == 'darwin' else actual_check_prerequisite()
RUSTC = None if shutil.which('rustc') else 'development-only rustc is not installed'

# (name, source, value of answer())
PROGRAMS = (
    ('generic-trait', '''
trait Scale<T> {
    fn scale(&self, x: T) -> T;
    fn twice(&self, x: T) -> T { let once = self.scale(x); self.scale(once) }
}
struct Add { by: u64 }
impl Scale<u64> for Add { fn scale(&self, x: u64) -> u64 { self.by + x } }
impl Scale<u32> for Add { fn scale(&self, x: u32) -> u32 { x * 2 } }
fn go<S: Scale<u64>>(s: &S) -> u64 { s.twice(3) }
pub fn answer() -> u64 { let s = Add { by: 10 }; go(&s) * 100 + <Add as Scale<u32>>::twice(&s, 5) as u64 }
''', 2320),
    ('impl-by-substitution', '''
trait Sum { fn sum(&self) -> u64; }
struct Pair<A, B> { a: A, b: B }
impl Sum for u64 { fn sum(&self) -> u64 { *self } }
impl Sum for u32 { fn sum(&self) -> u64 { *self as u64 * 1000 } }
impl<A: Sum, B> Sum for Pair<A, B> where B: Sum { fn sum(&self) -> u64 { self.a.sum() * 10 + self.b.sum() } }
pub fn answer() -> u64 { let p = Pair { a: Pair { a: 1u64, b: 2u64 }, b: 3u32 }; p.sum() }
''', 3120),
    ('blanket-impl', '''
trait Base { fn base(&self) -> u64; }
trait Twice { fn twice(&self) -> u64; fn four(&self) -> u64 { self.twice() * 2 } }
impl<T: Base> Twice for T { fn twice(&self) -> u64 { self.base() * 2 } }
struct A { v: u64 }
struct W<T> { t: T }
impl Base for A { fn base(&self) -> u64 { self.v } }
impl<T: Base> Base for W<T> { fn base(&self) -> u64 { self.t.base() + 1 } }
fn go<T: Twice>(t: &T) -> u64 { t.four() }
pub fn answer() -> u64 { let w = W { t: W { t: A { v: 5 } } }; go(&w) + w.twice() }
''', 42),
    ('associated-types-through-impls', '''
trait Get { type Out; fn get(&self) -> Self::Out; }
struct A { v: u64 }
struct W<T> { t: T }
impl Get for A { type Out = u64; fn get(&self) -> u64 { self.v } }
impl<T: Get> Get for W<T> { type Out = (T::Out, u32); fn get(&self) -> (<T as Get>::Out, u32) { (self.t.get(), 7) } }
fn first<G: Get<Out = (u64, u32)>>(g: &G) -> u64 { let r = g.get(); r.0 * 10 + r.1 as u64 }
fn read<G: Get>(g: &G) -> G::Out { g.get() }
pub fn answer() -> u64 {
    let w = W { t: A { v: 4 } };
    let inner: <A as Get>::Out = read(&w.t);
    first(&w) * 100 + inner
}
''', 4704),
    ('generic-trait-with-associated-type', '''
trait Join<T: Copy> { type Out; fn join(&self, x: T) -> Self::Out; }
struct K { v: u64 }
impl<T: Copy> Join<T> for K { type Out = (u64, T); fn join(&self, x: T) -> (u64, T) { (self.v, x) } }
fn go<J: Join<u32, Out = (u64, u32)>>(j: &J) -> u64 { let r = j.join(6); r.0 * 10 + r.1 as u64 }
pub fn answer() -> u64 { let k = K { v: 5 }; let r = k.join(9u64); go(&k) * 100 + r.1 }
''', 5609),
    ('trait-arguments-from-operands', '''
trait Take<T> { fn take(&self, x: T) -> u64; }
trait Make<T> { fn make(&self) -> T; }
struct S { v: u64 }
impl Take<u32> for S { fn take(&self, x: u32) -> u64 { self.v + x as u64 } }
impl Make<u64> for S { fn make(&self) -> u64 { self.v } }
fn give<A: Take<B>, B>(a: &A, b: B) -> u64 { a.take(b) }
fn made<A: Make<B>, B>(a: &A) -> B { a.make() }
pub fn answer() -> u64 { let s = S { v: 4 }; let m = made(&s); give(&s, 5) * 10 + m }
''', 94),
    ('impl-selected-in-a-generic-body-stays-selected', '''
trait Base { fn base(&self) -> u64; }
trait Mix<T: Base> { fn mix(&self, x: T) -> u64; }
struct S { v: u64 }
impl Base for S { fn base(&self) -> u64 { self.v } }
impl Base for u64 { fn base(&self) -> u64 { *self } }
impl S { fn mix(&self, x: S) -> u64 { 1000 } fn base(&self) -> u64 { 500 } }
impl<T: Base, U: Base> Mix<U> for T { fn mix(&self, x: U) -> u64 { self.base() * 10 + x.base() } }
fn go<A: Base, B: Base>(a: A, b: B) -> u64 { a.mix(b) }
pub fn answer() -> u64 { let s = S { v: 1 }; go(S { v: 7 }, 7u64) + s.mix(S { v: 0 }) + s.base() }
''', 1577),
    ('defaults-in-generic-impls', '''
trait Count {
    fn next(&mut self) -> u64;
    fn skip(&mut self, n: u64) -> u64 { let mut i = 0; while i < n { self.next(); i += 1; } self.next() }
    fn last<T: Copy>(&mut self, x: T) -> (T, u64) { (x, self.next()) }
}
struct By<T> { step: T, at: u64 }
trait Step { fn step(&self) -> u64; }
impl Step for u32 { fn step(&self) -> u64 { *self as u64 } }
impl Step for bool { fn step(&self) -> u64 { if *self { 100 } else { 0 } } }
impl<T: Step> Count for By<T> { fn next(&mut self) -> u64 { self.at += self.step.step(); self.at } }
pub fn answer() -> u64 {
    let mut a = By { step: 3u32, at: 0 };
    let mut b = By { step: true, at: 0 };
    let x = a.skip(2);
    let y = b.last(5u32);
    x + y.1 + y.0 as u64
}
''', 114),
    ('disjoint-by-bound-and-by-argument', '''
trait Kind { fn kind(&self) -> u64; }
trait Marked {}
trait Named<T> { fn named(&self) -> u64; }
struct A { v: u64 }
struct W<T> { t: T }
impl Marked for A {}
impl<T: Marked> Kind for T { fn kind(&self) -> u64 { 1 } }
impl<T> Kind for W<T> { fn kind(&self) -> u64 { 2 } }
impl<T> Named<T> for W<T> { fn named(&self) -> u64 { 3 } }
impl Named<u32> for W<u64> { fn named(&self) -> u64 { 4 } }
pub fn answer() -> u64 {
    let a = A { v: 0 };
    let w = W { t: 0u64 };
    a.kind() * 1000 + w.kind() * 100 + <W<u64> as Named<u64>>::named(&w) * 10 + <W<u64> as Named<u32>>::named(&w)
}
''', 1234),
    ('generic-supertraits-and-where', '''
trait Id { fn id(&self) -> u64; }
trait Named<T> where T: Copy, Self: Id { fn tag(&self, x: T) -> (u64, T) { (self.id(), x) } }
struct W<T> { t: T, n: u64 }
impl<T> Id for W<T> { fn id(&self) -> u64 { self.n } }
impl<T, U: Copy> Named<U> for W<T> {}
fn go<N: Named<u64>>(n: &N) -> u64 { let r = n.tag(3); r.0 * 10 + r.1 + n.id() }
pub fn answer() -> u64 { let w = W { t: true, n: 6 }; go(&w) }
''', 69),
    ('method-generic-over-trait-parameter', '''
trait Into2<T> { fn into2(&self) -> T; }
trait Fold<T> { fn fold<I: Into2<T>>(&self, i: &I) -> T; }
struct N { v: u64 }
struct Keep;
impl Into2<u64> for N { fn into2(&self) -> u64 { self.v } }
impl<T> Fold<T> for Keep { fn fold<J: Into2<T>>(&self, i: &J) -> T { i.into2() } }
pub fn answer() -> u64 { let k = Keep; let n = N { v: 31 }; <Keep as Fold<u64>>::fold(&k, &n) }
''', 31),
    ('recursion-through-generic-impls', '''
trait Depth { fn depth(&self) -> u64; }
struct Z;
struct S<T> { t: T }
impl Depth for Z { fn depth(&self) -> u64 { 0 } }
impl<T: Depth> Depth for S<T> { fn depth(&self) -> u64 { self.t.depth() + 1 } }
fn grow<T: Depth>(t: T) -> u64 { let s = S { t: S { t: t } }; s.depth() }
pub fn answer() -> u64 { grow(S { t: Z }) }
''', 3),
    ('modules', '''
mod shape {
    pub trait Area<U> { type Out; fn area(&self, unit: U) -> Self::Out; }
    pub struct Square<T> { pub side: T }
    impl<T: Copy + super::Wide> Area<u64> for Square<T> { type Out = u64; fn area(&self, unit: u64) -> u64 { self.side.wide() * unit } }
}
trait Wide { fn wide(self) -> u64; }
impl Wide for u32 { fn wide(self) -> u64 { self as u64 } }
mod user {
    use super::shape::Area;
    use super::shape::Square;
    pub fn total<X: Area<u64, Out = u64>>(x: &X) -> u64 { x.area(10) }
    pub fn go() -> u64 { let s = Square { side: 3u32 }; total(&s) + s.area(1) }
}
pub fn answer() -> u64 { user::go() }
''', 33),
    ('standard-iterator', '''
struct C { n: u64 }
impl Iterator for C { type Item = u64; fn next(&mut self) -> Option<u64> { if self.n == 0 { None } else { self.n -= 1; Some(self.n) } } }
fn sum<X: Iterator<Item = u64>>(mut x: X) -> u64 { let mut s = 0; while let Some(v) = x.next() { s += v; } s }
pub fn answer() -> u64 { sum(C { n: 4 }) }
''', 6),
)


# Implementations for references and results that borrow their argument: the
# loans are proven by a matching rustc check, the selection by PCC.
CHECKED_PROGRAMS = (
    ('mutable-reference-owner', '''
trait Step { fn step(&mut self) -> u64; }
struct R { v: u64 }
impl Step for R { fn step(&mut self) -> u64 { self.v += 1; self.v } }
impl<'a, X: ?Sized + Step> Step for &'a mut X { fn step(&mut self) -> u64 { (**self).step() + 100 } }
fn run<X: Step>(mut x: X) -> u64 { x.step(); x.step() }
pub fn answer() -> u64 { let mut r = R { v: 10 }; run(&mut r) * 1000 + r.step() }
''', 112013),
    ('reference-owner-by-its-bound', '''
trait D { fn d(&self) -> u64; }
impl<X: Copy> D for X { fn d(&self) -> u64 { 6 } }
struct N { v: u64 }
fn g<X>(x: &X) -> u64 { x.d() }
pub fn answer() -> u64 { let n = N { v: 1 }; g(&n) + n.v }
''', 7),
    ('borrowed-associated-type', '''
trait Get { type Item; fn get(&self) -> &Self::Item; fn me(&self) -> &Self { self } }
struct S<X> { x: X }
impl<X> Get for S<X> { type Item = X; fn get(&self) -> &X { &self.x } }
fn read<X: Get<Item = u32>>(x: &X) -> u64 { *x.me().get() as u64 }
pub fn answer() -> u64 { let s = S { x: 9u32 }; read(&s) }
''', 9),
    ('reference-instance', '''
fn id<X>(x: X) -> X { x }
pub fn answer() -> u64 { let a = 3u64; *id(&a) + *id::<&u64>(&a) + *id::<&_>(&a) }
''', 9),
    ('relaxed-parameter', '''
trait A { fn n(&self) -> u64; }
struct R { v: u64 }
impl A for R { fn n(&self) -> u64 { self.v } }
fn f<X>(x: &X) -> u64 where X: ?Sized + A { x.n() }
pub fn answer() -> u64 { let r = R { v: 3 }; f(&r) }
''', 3),
)


@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize('name,source,expected', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_generic_trait_programs_run_with_owned_tools(name, source, expected, tmp_path, monkeypatch):
    assert run_owned_u64_function(source, 'answer', tmp_path, monkeypatch) == expected


@pytest.mark.integration
@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or NO_CHECK)
@pytest.mark.parametrize('name,source,expected', CHECKED_PROGRAMS, ids=[row[0] for row in CHECKED_PROGRAMS])
def test_checked_reference_programs_run_with_owned_tools(name, source, expected, tmp_path, monkeypatch):
    checked = certify_source(source, tmp_path / 'check', target_triple=CHECK_TARGET)
    assert run_owned_u64_function(source, 'answer', tmp_path, monkeypatch, target_triple=CHECK_TARGET,
                                  rustc_check=checked) == expected


@pytest.mark.integration
@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or RUSTC)
@pytest.mark.parametrize('name,source,expected', PROGRAMS + CHECKED_PROGRAMS,
                         ids=[row[0] for row in PROGRAMS + CHECKED_PROGRAMS])
def test_rustc_builds_give_the_same_values(name, source, expected, tmp_path):
    raw = run_rustc_str_function(source, 'answer', tmp_path, output='&{call}.to_le_bytes()')
    assert int.from_bytes(raw, 'little') == expected


T = 'trait T {} trait U {} struct S<X> { x: X } struct R { x: u64 } '
G = 'trait T<A> {} trait U {} struct S<X> { x: X } struct R { x: u64 } '
O = 'trait P { type O; } trait Q { type O; } '
C = 'struct C { n: u64 } '

# (name, source, rustc's verdict)
CORPUS = (
    # Overlap: decided by headers and by bounds this crate alone can meet.
    ('overlap-blanket-concrete', T + 'impl<X> T for X {} impl T for R {}', 'E0119'),
    ('overlap-two-blankets', T + 'impl<X: U> T for X {} impl<X: Copy> T for X {}', 'E0119'),
    ('overlap-copy-primitive', T + 'impl<X: Copy> T for X {} impl T for u64 {}', 'E0119'),
    ('overlap-generic-concrete', T + 'impl<X> T for S<X> {} impl T for S<u64> {}', 'E0119'),
    ('overlap-tuples', T + 'impl<X> T for (X, u64) {} impl<X> T for (u32, X) {}', 'E0119'),
    ('overlap-repeated-parameter', T + 'impl<X> T for (X, X) {} impl<X> T for (u32, X) {}', 'E0119'),
    ('overlap-met-bound', T + 'impl<X: U> T for X {} impl T for R {} impl U for R {}', 'E0119'),
    ('overlap-bound-met-by-one-instance', T + 'impl<X: U> T for X {} impl<X> T for S<X> {} impl U for S<u64> {}', 'E0119'),
    ('overlap-bound-met-conditionally', T + 'impl<X: U> T for X {} impl<X> T for S<X> {} impl<X: U> U for S<X> {} impl U for R {}', 'E0119'),
    ('overlap-trait-argument', G + 'impl<A> T<A> for R {} impl T<u32> for R {}', 'E0119'),
    ('overlap-linked-argument', G + 'impl<A> T<A> for S<A> {} impl T<u64> for S<u64> {}', 'E0119'),
    ('overlap-projection', O + 'struct S<X> { x: X } trait T<A> {} impl<X: P> T<X::O> for S<X> {} impl<X: P> T<u32> for S<X> {}', 'E0119'),
    ('disjoint-tuples', T + 'impl<X> T for (X, u64) {} impl<X> T for (X, u32) {}', 'ok'),
    ('disjoint-repeated-parameter', T + 'impl<X> T for (X, X) {} impl T for (u32, u64) {}', 'ok'),
    ('disjoint-never-copy', T + 'impl<X: Copy> T for X {} impl<X> T for S<X> {}', 'ok'),
    ('disjoint-unmet-bound', T + 'impl<X: U> T for X {} impl<X> T for S<X> {}', 'ok'),
    ('disjoint-bound-met-by-another-instance', T + 'impl<X: U> T for X {} impl T for S<u32> {} impl U for S<u64> {}', 'ok'),
    ('disjoint-trait-arguments', G + 'impl T<u64> for R {} impl T<u32> for R {}', 'ok'),
    ('disjoint-linked-argument', G + 'impl<A> T<A> for S<A> {} impl T<u32> for S<u64> {}', 'ok'),
    # Headers.
    ('unconstrained', T + 'impl<X, Y> T for S<X> {}', 'E0207'),
    ('unconstrained-by-projection', O + 'struct S<X> { x: X } trait T {} impl<X: P> T for S<X::O> {}', 'E0207'),
    ('constrained-by-equality', O + 'struct S<X> { x: X } trait T {} impl<X: P<O = Y>, Y> T for S<X> {}', 'ok'),
    ('missing-trait-arguments', G + 'impl T for R {}', 'E0107'),
    ('extra-trait-arguments', G + 'impl T<u64, u32> for R {}', 'E0107'),
    ('unmet-trait-parameter-bound', 'trait T<A: Copy> {} struct R { x: u64 } impl T<R> for R {}', 'E0277'),
    ('unmet-parameter-bound-in-a-bound', 'trait V {} trait T<A: V> {} fn f<X: T<B>, B>(x: X) {}', 'E0277'),
    ('duplicate-trait-parameter', 'trait T<A, A> {}', 'E0403'),
    ('missing-supertrait', 'trait V {} trait T<A>: V {} struct R { x: u64 } impl T<u64> for R {}', 'E0277'),
    ('supertrait-from-blanket', 'trait V {} trait T<A>: V {} struct R { x: u64 } impl<X> V for X {} impl T<u64> for R {}', 'ok'),
    ('stricter-method', 'trait T { fn f(&self); } struct S<X> { x: X } impl<X> T for S<X> { fn f(&self) where X: Copy {} }', 'E0276'),
    ('wrong-method-type', 'trait T<A> { fn f(&self, a: A); } struct R { x: u64 } impl T<u64> for R { fn f(&self, a: u32) {} }', 'E0053'),
    # A trait of the core library: only a local type makes the header local.
    ('orphan-primitive', 'impl Iterator for u64 { type Item = u64; fn next(&mut self) -> Option<u64> { None } }', 'E0117'),
    ('orphan-tuple', C + 'impl Iterator for (C, u64) { type Item = u64; fn next(&mut self) -> Option<u64> { None } }', 'E0117'),
    ('orphan-blanket', 'trait V {} impl<X: V> Iterator for X { type Item = u64; fn next(&mut self) -> Option<u64> { None } }', 'E0210'),
    ('standard-missing-method', C + 'impl Iterator for C { type Item = u64; }', 'E0046'),
    ('standard-missing-type', C + 'impl Iterator for C { fn next(&mut self) -> Option<u64> { None } }', 'E0046'),
    ('standard-wrong-method', C + 'impl Iterator for C { type Item = u64; fn next(&mut self) -> Option<u32> { None } }', 'E0053'),
    ('standard-unmet', 'fn need<X: Iterator>(x: X) {} pub fn f() { need(3u64); }', 'E0277'),
    ('standard-shadowed', 'trait Iterator { fn go(&self) -> u64; } impl Iterator for u64 { fn go(&self) -> u64 { *self } }', 'ok'),
    # Associated types.
    ('ambiguous-projection', O + 'fn f<X: P + Q>(x: X, o: X::O) {}', 'E0221'),
    ('qualified-projection', O + 'fn f<X: P + Q>(x: X, o: <X as P>::O) -> <X as P>::O { o }', 'ok'),
    ('unknown-projection', O + 'fn f<X: P>(x: X, o: X::N) {}', 'E0220'),
    ('unknown-qualified-projection', O + 'fn f<X: P>(x: X, o: <X as P>::N) {}', 'E0576'),
    ('projection-without-a-bound', O + 'fn f<X>(x: X, o: <X as P>::O) {}', 'E0277'),
    ('projection-without-an-impl', O + 'fn f() { let o: <u64 as P>::O = 1; }', 'E0277'),
    ('associated-type-bound', 'trait V {} trait P { type O: V; } struct S<X> { x: X } impl<X> P for S<X> { type O = X; }', 'E0277'),
    ('associated-type-bound-met', 'trait V {} trait P { type O: V; } struct S<X> { x: X } impl<X: V> P for S<X> { type O = X; }', 'ok'),
    # Selection.
    ('unmet-impl-bound', 'trait V {} trait T { fn f(&self); } impl<X: V> T for X { fn f(&self) {} } fn g<X: T>(x: &X) {} pub fn h() { let a = 1u64; g(&a); }', 'E0277'),
    ('unmet-impl-bound-by-method', 'trait V {} trait T { fn f(&self); } struct S<X> { x: X } impl<X: V> T for S<X> { fn f(&self) {} } pub fn h() { let a = S { x: 1u64 }; a.f(); }', 'E0599'),
    ('unmet-equality', O + 'impl P for u64 { type O = u32; } fn g<X: P<O = u64>>(x: X) {} pub fn h() { let a = 1u64; g(a); }', 'E0271'),
    ('missing-trait-argument-impl', G + 'impl T<u64> for R {} fn g<X: T<u32>>(x: X) {} pub fn h() { g(R { x: 1 }); }', 'E0277'),
    ('ambiguous-method', 'trait D { fn d(&self); } trait E { fn d(&self); } impl D for u64 { fn d(&self) {} } impl<X> E for X { fn d(&self) {} } pub fn h() { let a = 1u64; a.d(); }', 'E0034'),
    ('trait-not-in-scope', 'mod m { pub trait D<A> { fn d(&self, a: A); } impl D<u64> for u64 { fn d(&self, a: u64) {} } } pub fn h() { let a = 1u64; a.d(1); }', 'E0599'),
    ('unmet-argument-bound', 'trait D<A: Copy> { fn d(&self, a: A); } struct R { x: u64 } impl<A: Copy> D<A> for u64 { fn d(&self, a: A) {} } pub fn h() { let a = 1u64; a.d(R { x: 1 }); }', 'E0277'),
    ('unbounded-method', 'trait D { fn d(&self); } impl<X: Copy> D for X { fn d(&self) {} } fn g<X>(x: X) { x.d(); }', 'E0599'),
    ('growing-obligation', 'trait T<A> {} struct S<X> { x: X } impl<X: T<S<A>>, A> T<A> for X {} fn g<X: T<u64>>(x: X) {} pub fn h() { let a = 1u64; g(a); }', 'E0275'),
    ('endless-obligation', 'trait D { fn d(&self); } struct S<X> { x: X } impl<X> D for X where S<X>: D { fn d(&self) {} }', 'gap'),
)
MESSAGES = {'E0277': r'\(rustc E0277(/E0271)?\)',
            'gap': 'concrete/compound predicates are not implemented'}


@pytest.mark.parametrize('name,source,verdict', CORPUS, ids=[row[0] for row in CORPUS])
def test_coherence_and_selection_are_decided_without_rustc(name, source, verdict, monkeypatch):
    monkeypatch.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('owned admission ran a tool'))
    if verdict == 'ok':
        assert not compile_rust(source).externally_checked
    else:
        with pytest.raises(RustError, match=MESSAGES.get(verdict, rf'\(rustc {verdict}\)')):
            compile_rust(source)


@pytest.mark.integration
@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=RUSTC)
def test_rustc_gives_the_same_verdicts(tmp_path):
    for index, (name, source, verdict) in enumerate(CORPUS):
        if verdict == 'gap':
            continue
        path = tmp_path / f'case{index}.rs'
        path.write_text(source + '\n')
        run = subprocess.run([shutil.which('rustc'), '--crate-type=lib', '--edition=2021', '--emit=metadata',
                              '-A', 'warnings', str(path), '-o', str(tmp_path / f'case{index}.rmeta')],
                             capture_output=True, text=True, timeout=60)
        codes = sorted(set(re.findall(r'error\[(E\d+)\]', run.stderr)))
        assert (run.returncode == 0, codes) == ((True, []) if verdict == 'ok' else (False, [verdict])), \
            (name, run.stderr)


GAPS = (
    ('several-impls-of-one-trait', 'trait D<A> { fn d(&self, a: A) -> u64; } impl D<u64> for u64 { fn d(&self, a: u64) -> u64 { 1 } } '
     'impl D<u32> for u64 { fn d(&self, a: u32) -> u64 { 2 } } pub fn h() -> u64 { let a = 1u64; a.d(1u32) }',
     r'several `D<\.\.>` implementations have `d`, and choosing one by the call\'s operands is not implemented'),
    ('method-bound-on-a-trait-parameter', 'trait T<A> { fn f(&self, a: A) where A: Copy; }',
     'concrete/compound predicates are not implemented'),
    ('other-iterator-methods', C + 'impl Iterator for C { type Item = u64; fn next(&mut self) -> Option<u64> { None } } '
     'pub fn f() -> usize { let c = C { n: 1 }; c.count() }',
     'no method `count` in the owned `Iterator` contract, which declares only Item, next, size_hint'),
    ('trait-lifetime', "trait T<'a> {}", 'lifetime parameters on traits are not implemented'),
    ('default-argument', 'trait T<A = u64> {}', 'default arguments require'),
    ('generic-supertrait', 'trait V<A> {} trait T: V<u64> {}', 'generic supertraits are not implemented'),
    ('trait-object', 'trait T<A> { fn f(&self); } fn f(x: &dyn T<u64>) {}', 'one local nongeneric principal trait'),
    ('associated-const', 'trait T { const N: usize; } struct S<X> { x: X } impl<X> T for S<X> { const N: usize = 1; }',
     'associated constants require a concrete local non-generic owner'),
    ('unresolved-trait-argument', 'trait D<A> { fn d(&self) -> u64; } impl<A> D<A> for u64 { fn d(&self) -> u64 { 1 } } '
     'pub fn h() -> u64 { let a = 1u64; a.d() }', 'cannot infer trait argument A'),
)


@pytest.mark.parametrize('name,source,message', GAPS, ids=[row[0] for row in GAPS])
def test_other_generic_trait_forms_are_explicit(name, source, message):
    with pytest.raises(RustError, match=message):
        compile_rust(source)
