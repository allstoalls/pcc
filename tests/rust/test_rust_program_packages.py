"""Cargo packages through the whole-crate Rust frontend: what the Cargo Book says about manifests and build scripts.

A package has a path dependency with features, a build script that writes source and compiles C, and a procedural
macro. An extension module is a package that describes Python's C interface itself, as `pyo3-ffi` does, and takes the
layouts from pcc's header. pcc compiles and links all of it, build script and macro included. The sources of Rust's
library come from `program_sources`.
"""
import os
import subprocess
from pathlib import Path

import pytest

from tests.python.capi_extension_probe import run_probe
from tests.rust import program_sources

UNAVAILABLE = program_sources.UNAVAILABLE

APPLICATION = {
    "app/Cargo.toml": """
[package]
name = "app"
version = "1.2.3"
edition = "2021"

[dependencies]
measures = { path = "../measures", features = ["loud"] }
describe = { path = "../describe" }

[target.'cfg(windows)'.dependencies]
missing = "1"
""",
    "app/Cargo.lock": "version = 4\n",
    "app/src/main.rs": r"""
mod detail;
use describe::{twice, Describe};

#[derive(Describe)]
#[allow(dead_code)]
struct Point { x: i32, y: Vec<String> }

#[twice]
fn count(total: &mut i32) { *total += 1; }

fn main() {
    println!("{} {}", env!("CARGO_PKG_NAME"), env!("CARGO_PKG_VERSION"));
    println!("{}", Point::describe());
    let mut total = 0;
    count(&mut total);
    println!("{total} {} {}", detail::inner::name(), measures::volume());
    println!("{:?} {}", measures::TABLE, measures::scaled(7));
}
""",
    "app/src/detail/mod.rs": "pub mod inner;\n",
    "app/src/detail/inner.rs": "pub fn name() -> &'static str { module_path!() }\n",
    "measures/Cargo.toml": """
[package]
name = "measures"
version = "0.1.0"
edition = "2021"

[features]
default = ["plain"]
plain = []
loud = ["plain"]
quiet = []
""",
    "measures/build.rs": r"""
use std::{env, fs, path::PathBuf, process::Command};

fn run(tool: &str, arguments: &[&str]) {
    let tool = env::var(tool).unwrap();
    let status = Command::new(&tool).args(arguments).status().unwrap();
    assert!(status.success(), "{tool} {arguments:?}");
}

fn main() {
    let out = PathBuf::from(env::var("OUT_DIR").unwrap());
    let squares: Vec<u32> = (1..=4).map(|n| n * n).collect();
    fs::write(out.join("table.rs"), format!("pub static TABLE: [u32; {}] = {squares:?};", squares.len())).unwrap();
    let object = out.join("scale.o");
    let library = out.join("libscale.a");
    run("CC", &["-O2", "-c", "src/scale.c", "-DFACTOR=6", "-o", object.to_str().unwrap()]);
    run("AR", &["cq", library.to_str().unwrap(), object.to_str().unwrap()]);
    println!("cargo:rustc-link-search=native={}", out.display());
    println!("cargo:rustc-link-lib=static=scale");
    println!("cargo:rustc-check-cfg=cfg(tuned)");
    if env::var_os("CARGO_FEATURE_LOUD").is_some() && env::var_os("CARGO_FEATURE_QUIET").is_none() {
        println!("cargo:rustc-cfg=tuned");
    }
}
""",
    "measures/src/scale.c": "int scale(int value) { return value * FACTOR; }\n",
    "measures/src/lib.rs": r"""
include!(concat!(env!("OUT_DIR"), "/table.rs"));
extern "C" { fn scale(value: i32) -> i32; }
pub fn scaled(value: i32) -> i32 { unsafe { scale(value) } }
pub fn volume() -> &'static str {
    if cfg!(all(tuned, feature = "plain", not(feature = "quiet"))) { "loud" } else { "other" }
}
""",
    "describe/Cargo.toml": """
[package]
name = "describe"
version = "0.1.0"
edition = "2021"

[lib]
proc-macro = true
""",
    "describe/src/lib.rs": r"""
use proc_macro::{Delimiter, TokenStream, TokenTree};

#[proc_macro_derive(Describe)]
pub fn derive(input: TokenStream) -> TokenStream {
    let mut name = None;
    let mut fields = 0;
    let mut tokens = input.into_iter().peekable();
    while let Some(token) = tokens.next() {
        match token {
            TokenTree::Ident(word) if word.to_string() == "struct" => name = tokens.next(),
            TokenTree::Group(group) if group.delimiter() == Delimiter::Brace => {
                fields = group.stream().into_iter().filter(|t| matches!(t, TokenTree::Punct(p) if p.as_char() == ',')).count() + 1;
            }
            _ => {}
        }
    }
    let name = name.unwrap();
    format!("impl {name} {{ fn describe() -> String {{ format!(\"{{}} has {{}} fields\", \"{name}\", {fields}) }} }}")
        .parse().unwrap()
}

#[proc_macro_attribute]
pub fn twice(_: TokenStream, item: TokenStream) -> TokenStream {
    item.into_iter().map(|token| match token {
        TokenTree::Group(body) if body.delimiter() == Delimiter::Brace => {
            let mut inside = body.stream();
            inside.extend(body.stream());
            TokenTree::Group(proc_macro::Group::new(Delimiter::Brace, inside))
        }
        other => other,
    }).collect()
}
""",
}
OUTPUT = "app 1.2.3\nPoint has 2 fields\n2 app::detail::inner loud\n[1, 4, 9, 16] 42\n"

EXTENSION = {
    "interface/Cargo.toml": """
[package]
name = "interface"
version = "0.1.0"
edition = "2021"
links = "python"
""",
    # CPython's own layouts, with the names that pyo3-ffi has for them. `PyMemberDef.type` is a keyword in Rust.
    "interface/src/lib.rs": r"""
#![allow(non_snake_case, non_camel_case_types, non_upper_case_globals)]
use std::ffi::{c_char, c_int, c_uint, c_void};
pub type Py_ssize_t = isize;
#[repr(C)] pub struct PyObject { pub ob_refcnt: Py_ssize_t, pub ob_type: *mut PyTypeObject }
#[repr(C)] pub struct PyTypeObject { _private: [u8; 0] }
#[repr(C)] pub struct PyMemberDef {
    pub name: *const c_char, pub type_code: c_int, pub offset: Py_ssize_t, pub flags: c_int, pub doc: *const c_char,
}
#[repr(C)] pub struct PyType_Slot { pub slot: c_int, pub pfunc: *mut c_void }
#[repr(C)] pub struct PyType_Spec {
    pub name: *const c_char, pub basicsize: c_int, pub itemsize: c_int, pub flags: c_uint, pub slots: *mut PyType_Slot,
}
#[repr(C)] pub struct PyModuleDef_Base {
    pub ob_base: PyObject, pub m_init: Option<extern "C" fn() -> *mut PyObject>, pub m_index: Py_ssize_t,
    pub m_copy: *mut PyObject,
}
pub const Py_T_OBJECT_EX: c_int = 16;
pub const Py_READONLY: c_int = 1;
extern "C" {
    pub fn PyType_FromSpec(spec: *mut PyType_Spec) -> *mut PyObject;
    pub fn PyModule_AddObjectRef(module: *mut PyObject, name: *const c_char, value: *mut PyObject) -> c_int;
    pub fn PyImport_AddModuleRef(name: *const c_char) -> *mut PyObject;
    pub fn PyTuple_GetItem(tuple: *mut PyObject, index: Py_ssize_t) -> *mut PyObject;
    pub fn PyTuple_Size(tuple: *mut PyObject) -> Py_ssize_t;
    pub fn PyType_GenericAlloc(kind: *mut PyTypeObject, items: Py_ssize_t) -> *mut PyObject;
    pub fn PyObject_Free(object: *mut c_void);
}
pub unsafe fn Py_INCREF(object: *mut PyObject) { (*object).ob_refcnt += 1 }
pub unsafe fn Py_DECREF(object: *mut PyObject) { (*object).ob_refcnt -= 1 }
""",
    "pairs/Cargo.toml": """
[package]
name = "pairs"
version = "0.1.0"
edition = "2021"

[lib]
crate-type = ["cdylib"]

[dependencies]
interface = { path = "../interface" }
""",
    "pairs/Cargo.lock": "version = 4\n",
    "pairs/src/lib.rs": r"""
use interface::*;
use std::ffi::{c_int, c_void};
use std::mem::{offset_of, size_of};
use std::ptr::{addr_of_mut, null, null_mut};

#[repr(C)]
struct Pair { head: PyObject, first: *mut PyObject, second: *mut PyObject }

static mut MEMBERS: [PyMemberDef; 3] = [
    PyMemberDef { name: c"first".as_ptr(), type_code: Py_T_OBJECT_EX, offset: offset_of!(Pair, first) as isize,
                  flags: Py_READONLY, doc: null() },
    PyMemberDef { name: c"second".as_ptr(), type_code: Py_T_OBJECT_EX, offset: offset_of!(Pair, second) as isize,
                  flags: 0, doc: null() },
    PyMemberDef { name: null(), type_code: 0, offset: 0, flags: 0, doc: null() },
];

unsafe extern "C" fn new(kind: *mut PyTypeObject, arguments: *mut PyObject, _: *mut PyObject) -> *mut PyObject {
    let pair = PyType_GenericAlloc(kind, 0) as *mut Pair;
    if !pair.is_null() && PyTuple_Size(arguments) == 2 {
        for (index, place) in [&mut (*pair).first, &mut (*pair).second].into_iter().enumerate() {
            let value = PyTuple_GetItem(arguments, index as isize);
            Py_INCREF(value);
            *place = value;
        }
    }
    pair as *mut PyObject
}

unsafe extern "C" fn dealloc(object: *mut PyObject) {
    let pair = object as *mut Pair;
    for value in [(*pair).first, (*pair).second] {
        if !value.is_null() { Py_DECREF(value) }
    }
    PyObject_Free(object as *mut c_void);
}

#[no_mangle]
pub unsafe extern "C" fn PyInit_pairs() -> *mut PyObject {
    let mut slots = [
        PyType_Slot { slot: 65, pfunc: new as *mut c_void },
        PyType_Slot { slot: 52, pfunc: dealloc as *mut c_void },
        PyType_Slot { slot: 72, pfunc: addr_of_mut!(MEMBERS) as *mut c_void },
        PyType_Slot { slot: 0, pfunc: null_mut() },
    ];
    let mut spec = PyType_Spec {
        name: c"pairs.Pair".as_ptr(), basicsize: size_of::<Pair>() as c_int, itemsize: 0, flags: 0,
        slots: slots.as_mut_ptr(),
    };
    let module = PyImport_AddModuleRef(c"pairs".as_ptr());
    let kind = PyType_FromSpec(&mut spec);
    if module.is_null() || kind.is_null() || PyModule_AddObjectRef(module, c"Pair".as_ptr(), kind) < 0 {
        return null_mut();
    }
    module
}
""",
}
PROGRAM = """\
import sys
import pairs

class Value:
    def __del__(self):
        print("gone")

pair = pairs.Pair("left", 7)
print(pair.first, pair.second, type(pair).__name__)
pair.second = "right"
print(pair.second)
try:
    pair.first = 1
except AttributeError as error:
    print(error)
pair = pairs.Pair(Value(), None)
print(type(pair.first).__name__, pair.second)
del pair
print("end")
"""
PRINTED = "left 7 Pair\nright\nreadonly attribute\nValue None\ngone\nend\n"


def write(directory, files):
    for name, text in files.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


@pytest.fixture
def session(tmp_path_factory, pcc_runtime_archive):
    return program_sources.session(str(tmp_path_factory.getbasetemp() / "rust-programs"), str(pcc_runtime_archive))


@pytest.mark.integration
@pytest.mark.xdist_group(name="rust-program-library")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_package_with_build_script_macros_and_c(session, tmp_path):
    write(tmp_path, APPLICATION)
    binary = tmp_path / "program"
    binary.write_bytes(session.package_program(str(tmp_path / "app")))
    binary.chmod(0o755)
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
    assert (result.returncode, result.stdout, result.stderr) == (0, OUTPUT, "")


@pytest.mark.integration
@pytest.mark.xdist_group(name="rust-program-library")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_extension_module_takes_layouts_from_the_header(session, tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    write(tmp_path, EXTENSION)
    site = tmp_path / "site"
    symbols = Path(str(pcc_runtime_archive) + ".capi_syms").read_text().split()
    used = session.extension(str(tmp_path / "pairs"), str(site / "pairs.so"), "pairs", symbols)
    assert "_PyType_FromSpec" in used
    main, binary = tmp_path / "main.py", tmp_path / "main"
    main.write_text(PROGRAM)
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(site))
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run_probe([str(binary)], tmp_path, PRINTED)


@pytest.mark.integration
@pytest.mark.xdist_group(name="rust-program-library")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_fields_that_the_header_lacks_are_refused(session, tmp_path):
    from pcc.frontends.rust.program.tokens import RustError

    files = dict(EXTENSION)
    files["interface/src/lib.rs"] = files["interface/src/lib.rs"].replace(
        "pub doc: *const c_char,\n}", "pub doc: *const c_char, pub extra: c_int,\n}", 1)
    files["pairs/src/lib.rs"] = files["pairs/src/lib.rs"].replace("doc: null() }", "doc: null(), extra: 1 }")
    write(tmp_path, files)
    with pytest.raises(RustError, match="no field `(type_code|extra)` in `PyMemberDef`"):
        session.extension_objects(str(tmp_path / "pairs"))


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or (
    None if program_sources.CARGO else "requires cargo with rustc " + program_sources.LIBRARY_VERSION[0]))
def test_cargo_reference_agrees(tmp_path):
    """Cargo, rustc and the C compiler of the machine as a labeled reference for the package."""
    files = {name: text.replace("\n[target.'cfg(windows)'.dependencies]\nmissing = \"1\"\n", "")
             for name, text in APPLICATION.items()}
    write(tmp_path, files)
    environment = {**os.environ, "CARGO_TARGET_DIR": str(tmp_path / "target"), "CC": "cc", "AR": "ar",
                   "RUSTC": str(program_sources.RUSTC)}
    result = subprocess.run([str(program_sources.CARGO), "run", "--offline", "--quiet"], cwd=tmp_path / "app",
                            capture_output=True, text=True, timeout=120, env=environment)
    assert (result.returncode, result.stdout) == (0, OUTPUT), result.stderr
