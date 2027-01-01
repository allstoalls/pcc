"""What the tests of `pcc.frontends.rust.program` share.

`functions` compiles a crate with the small core library below and loads its functions into this process, without any
sources of Rust's own library. Programs that use `std` need them: `LIBRARY` is the directory `library` of the component
`rust-src` of LIBRARY_VERSION, from PCC_RUST_LIBRARY or an installed toolchain, and `STORES` are directories with the
packages that `std` itself depends on, from PCC_RUST_CRATES or Cargo's registry. pcc reads those files as sources. No
rustc takes part, except in the tests that say they compare with it.
"""
import glob
import os
import sys
from functools import cache
from pathlib import Path

from pcc.frontends.rust.program import codegen, names, traits
from pcc.frontends.rust.program.target import LIBRARY_VERSION, configuration

TARGET = "arm64-apple-darwin"
HOST_RUNS_TARGET = sys.platform == "darwin" and os.uname().machine == "arm64"

CORE = r"""
#![feature(no_core, lang_items, intrinsics, rustc_attrs, unboxed_closures, arbitrary_self_types, fundamental)]
#![no_core]
#![no_std]
#[lang = "pointee_sized"] pub trait PointeeSized {}
#[lang = "meta_sized"] pub trait MetaSized: PointeeSized {}
#[lang = "sized"] pub trait Sized: MetaSized {}
#[lang = "legacy_receiver"] pub trait LegacyReceiver {}
impl<T: MetaSized> LegacyReceiver for &T {}
impl<T: MetaSized> LegacyReceiver for &mut T {}
#[lang = "copy"] pub trait Copy {}
#[lang = "sync"] pub unsafe auto trait Sync {}
#[lang = "tuple_trait"] pub trait Tuple {}
macro_rules! numbers { ($($t:ty)*) => { $(
    impl Copy for $t {}
    impl Add for $t { type Output = $t; fn add(self, rhs: $t) -> $t { self + rhs } }
    impl PartialEq for $t { fn eq(&self, other: &$t) -> bool { *self == *other } }
)* } }
#[lang = "add"] pub trait Add<Rhs = Self> { type Output; fn add(self, rhs: Rhs) -> Self::Output; }
#[lang = "eq"] pub trait PartialEq<Rhs: MetaSized = Self>: MetaSized { fn eq(&self, other: &Rhs) -> bool; }
numbers! { u8 i32 i64 u64 usize }
impl Copy for bool {}
impl<T: MetaSized> Copy for &T {}
impl<T: MetaSized> Copy for *const T {}
impl<T: MetaSized> Copy for *mut T {}
#[lang = "drop"] pub trait Drop { fn drop(&mut self); }
#[lang = "drop_in_place"] unsafe fn drop_in_place<T: MetaSized>(to_drop: *mut T) { unsafe { drop_in_place(to_drop) } }
#[lang = "fn_once"] #[fundamental] #[rustc_paren_sugar] pub trait FnOnce<Args: Tuple> {
    #[lang = "fn_once_output"] type Output;
    extern "rust-call" fn call_once(self, args: Args) -> Self::Output;
}
#[lang = "fn_mut"] #[fundamental] #[rustc_paren_sugar] pub trait FnMut<Args: Tuple>: FnOnce<Args> {
    extern "rust-call" fn call_mut(&mut self, args: Args) -> Self::Output;
}
#[lang = "fn"] #[fundamental] #[rustc_paren_sugar] pub trait Fn<Args: Tuple>: FnMut<Args> {
    extern "rust-call" fn call(&self, args: Args) -> Self::Output;
}
#[lang = "unsize"] pub trait Unsize<T: PointeeSized>: PointeeSized {}
#[lang = "coerce_unsized"] pub trait CoerceUnsized<T> {}
impl<'a, 'b: 'a, T: MetaSized + Unsize<U>, U: MetaSized> CoerceUnsized<&'a U> for &'b T {}
#[lang = "panic_location"] struct Location<'a> { file: &'a str, line: u32, column: u32 }
#[lang = "panic_bounds_check"] #[track_caller] fn panic_bounds_check(index: usize, len: usize) -> ! { loop {} }
#[lang = "panic"] #[track_caller] fn panic(text: &'static str) -> ! { loop {} }
"""


def crate(tmp_path, text, name="sample"):
    """A crate read from text that brings `CORE` along."""
    path = tmp_path / (name + ".rs")
    path.write_text(CORE + text)
    found = names.Crate(name, str(path), 2024, configuration(TARGET), {})
    found.read(None)
    return found


def compiled(tmp_path, text):
    """The intermediate code of what the crate exports."""
    found = crate(tmp_path, text)
    world = traits.Program()
    world.add(found)
    emitter = codegen.Emitter(world)
    emitter.compile([item for item in found.items if item.kind == "fn" and "no_mangle" in item.attributes])
    return emitter.unit.texts(1)[0]


def functions(tmp_path, text):
    """The memory with the program and the addresses of its functions. The memory has to outlive their use."""
    from pcc.backend.host_owned_load import load_functions

    return load_functions([("sample", compiled(tmp_path, text))], TARGET)


def _library():
    given = os.environ.get("PCC_RUST_LIBRARY")
    if given:
        return Path(given)
    for home in (os.environ.get("RUSTUP_HOME"), str(Path.home() / ".rustup")):
        for found in sorted(glob.glob(os.path.join(home or "", "toolchains", LIBRARY_VERSION[0] + "-*"))):
            library = Path(found) / "lib/rustlib/src/rust/library"
            if (library / "std/src/lib.rs").exists():
                return library
    return None


def _stores():
    given = os.environ.get("PCC_RUST_CRATES")
    if given:
        return [p for p in given.split(os.pathsep) if p]
    home = os.environ.get("CARGO_HOME") or str(Path.home() / ".cargo")
    return sorted(glob.glob(os.path.join(home, "registry", "src", "*")))


LIBRARY, STORES = _library(), _stores()


def _tool(name):
    """A program of the toolchain that the sources belong to, for references."""
    path = None if LIBRARY is None else LIBRARY.parents[4] / "bin" / name
    return path if path is not None and path.exists() else None


RUSTC, CARGO = _tool("rustc"), _tool("cargo")


def _missing():
    if not HOST_RUNS_TARGET:
        return "requires an arm64 Darwin host"
    if LIBRARY is None:
        return "requires the sources of Rust's library " + LIBRARY_VERSION[0] + " (PCC_RUST_LIBRARY)"
    if not any(glob.glob(os.path.join(glob.escape(s), "rustc-literal-escaper-*")) for s in STORES):
        return "requires the packages that Rust's library uses (PCC_RUST_CRATES)"
    return None


UNAVAILABLE = _missing()


@cache
def session(directory, archive):
    from pcc.frontends.rust.program.builds import Session

    return Session(TARGET, str(LIBRARY), STORES, directory, archive, jobs=2)
