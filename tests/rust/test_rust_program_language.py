"""The whole-crate Rust frontend without Rust's library: a crate with its own language items, run in this process.

The Rust Reference's traits and trait objects, generics, closures, patterns with bindings, ranges and guards, and the
order in which destructors run. pcc reads, checks and compiles everything; no rustc takes part.
"""
import ctypes

import pytest

from pcc.frontends.rust.program import builds, tokens, traits
from tests.rust import program_sources

UNAVAILABLE = None if program_sources.HOST_RUNS_TARGET else "requires an arm64 Darwin host"

PROGRAM = r"""
trait Shape { fn area(&self) -> i32; fn twice(&self) -> i32 { self.area() + self.area() } }
struct Square(i32);
struct Pair { a: i32, b: i32 }
impl Shape for Square { fn area(&self) -> i32 { self.0 * self.0 } }
impl Shape for Pair { fn area(&self) -> i32 { self.a * self.b } fn twice(&self) -> i32 { 1 } }
fn total(shapes: [&dyn Shape; 2]) -> i32 { shapes[0].twice() + shapes[1].twice() }
fn add_all<T: Add<Output = T> + Copy>(a: T, b: T) -> T { a + b + b }
fn apply<F: FnMut(i32)>(mut f: F) { f(1); f(20); }
enum Tree { Leaf, Node(i32, u8), Named { left: i64 } }
fn weigh(tree: &Tree) -> i32 {
    match tree {
        Tree::Leaf => 1,
        Tree::Node(n @ 10..=20, _) => *n,
        Tree::Node(n, k) if *k == 3u8 => *n + 1000,
        Tree::Node(..) => 2,
        Tree::Named { left } => *left as i32,
    }
}
struct Loud<'a>(&'a mut i32, i32);
impl<'a> Drop for Loud<'a> { fn drop(&mut self) { *self.0 = *self.0 * 10 + self.1; } }

#[unsafe(no_mangle)] pub extern "C" fn shapes(a: i32, b: i32) -> i32 { total([&Square(a), &Pair { a, b }]) }
#[unsafe(no_mangle)] pub extern "C" fn generic(a: i32, b: i64) -> i64 { add_all(b, 5) + add_all(a, a) as i64 }
#[unsafe(no_mangle)] pub extern "C" fn closures(a: i32) -> i32 {
    let mut sum = a;
    apply(|n| sum = sum + n * a);
    sum
}
#[unsafe(no_mangle)] pub extern "C" fn enums(k: i32, n: i32) -> i32 {
    weigh(&match k { 0 => Tree::Leaf, 1 => Tree::Node(n, 3), 2 => Tree::Node(n, 4), _ => Tree::Named { left: n as i64 } })
}
#[unsafe(no_mangle)] pub extern "C" fn drops(more: bool) -> i32 {
    let mut log = 0;
    {
        let log = &mut log as *mut i32;
        let _a = Loud(unsafe { &mut *log }, 1);
        let _b = Loud(unsafe { &mut *log }, 2);
        if more { let _c = Loud(unsafe { &mut *log }, 3); }
    }
    log
}
"""
INT, LONG, BOOL = ctypes.c_int32, ctypes.c_int64, ctypes.c_bool
CALLS = {  # What goes in, what comes out, and the calls.
    "shapes": ((INT, INT), INT, {(3, 4): 19, (-2, 9): 9}),
    "generic": ((INT, LONG), LONG, {(2, 7): 23, (-1, 1 << 40): (1 << 40) + 7}),
    "closures": ((INT,), INT, {(2,): 44, (0,): 0}),
    "enums": ((INT, INT), INT, {(0, 0): 1, (1, 15): 15, (1, 5): 1005, (2, 5): 2, (2, 20): 20, (3, 9): 9}),
    "drops": ((BOOL,), INT, {(True,): 321, (False,): 21}),
}


@pytest.fixture(scope="module")
def loaded(tmp_path_factory):
    return program_sources.functions(tmp_path_factory.mktemp("rust"), PROGRAM)


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name", sorted(CALLS))
def test_language_features_run(name, loaded):
    takes, gives, calls = CALLS[name]
    _, symbols = loaded
    function = ctypes.CFUNCTYPE(gives, *takes)(symbols["_" + name])
    assert {given: function(*given) for given in calls} == calls


def test_a_missing_language_item_is_an_error():
    with pytest.raises(tokens.RustError, match="no crate defines the language item `exchange_malloc`"):
        traits.Program().lang["exchange_malloc"]


@pytest.mark.parametrize("text, message", (
    ("fn wrong() -> i32 { true }", "i32"),
    ("fn wrong() -> i32 { missing }", "missing"),
    ("struct Only; fn wrong(a: Only) -> Only { a + a }", "Only"),
))
def test_wrong_functions_are_refused_also_if_nothing_calls_them(text, message, tmp_path):
    crate = program_sources.crate(tmp_path, text)
    traits.Program().add(crate)
    with pytest.raises(tokens.RustError, match=message):
        builds.check_bodies(crate)
