"""Enum-level non_exhaustive retains the original declaration and foreign gate.

Rust Reference attributes/type_system: non_exhaustive does not restrict use
inside the defining crate. PCC does not yet admit foreign enum types at all.
No system library, foreign type ABI, or external check token is synthesized.
"""
from hashlib import sha256
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile

import pytest

from pcc.frontends.rust import CfgOptions, RustError, RustSourceDependency, compile_rust, compile_rust_crate
from pcc.frontends.rust.configuration import OwnedRustConfiguration
from pcc.frontends.rust.crate_context import parse_crate_sources
from pcc.frontends.rust.syntax import Parser
from tests.rust.str_execution import UNAVAILABLE, run_owned_u64_function

TARGET = "x86_64-unknown-linux-gnu"
ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "projects/orjson-3.13.0-build-sources/registry/find-msvc-tools-0.1.14.crate"
ARCHIVE_SHA = "aedcfb3409746eddb02b9e19ebda1c3394f759a152e48ee875a0844d1b955484"
SOURCE_SHA = "62862c642802e52167a1d916538cfd165e088bda9bce851522da4405af3b2d4b"

SOURCE = '''mod data {
    #[non_exhaustive]
    pub enum E { A(u64), B }
}
use data::E as Alias;
pub fn answer()->u64 {
    match Alias::A(42) { Alias::A(x)=>x, Alias::B=>0 }
}
'''


def test_marker_is_owned_by_canonical_enum_and_same_crate_coverage_remains_closed(monkeypatch):
    from pcc.frontends.rust.module_resolution import ModuleResolution, inline_crate
    monkeypatch.setattr(subprocess, "Popen", lambda *_a, **_k: pytest.fail("external tool in owned enum"))
    parser = Parser(SOURCE, edition=2021)
    funcs = parser.parse()
    resolved = ModuleResolution(inline_crate(parser, funcs))
    enum, = resolved.enums
    marker = enum.non_exhaustive
    assert marker.token.text == "non_exhaustive"
    assert SOURCE[slice(*marker.source_span)] == "#[non_exhaustive]"
    actual = compile_rust(SOURCE, target_triple=TARGET)
    assert actual.emit_object().startswith(b"\x7fELF")
    # A root-only declaration without scoped linkage identity has exactly
    # the same emitted bytes. The aliased module case above intentionally
    # retains source-bound nominal/link identities instead.
    direct = "#[non_exhaustive] enum E{A(u64),B} pub fn answer()->u64{match E::A(42){E::A(x)=>x,E::B=>0}}"
    marked = compile_rust(direct, target_triple=TARGET)
    unmarked = compile_rust(direct.replace("#[non_exhaustive] ", ""), target_triple=TARGET)
    assert marked.emit_object() == unmarked.emit_object()
    with pytest.raises(RustError, match="non-exhaustive match"):
        compile_rust(SOURCE.replace(", Alias::B=>0", ""), target_triple=TARGET)


@pytest.mark.xdist_group(name="rust-native-reference")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_same_crate_marked_enum_executes_with_owned_backend(tmp_path, monkeypatch):
    assert run_owned_u64_function(SOURCE, "answer", tmp_path, monkeypatch) == 42


@pytest.mark.integration
@pytest.mark.xdist_group(name="rust-native-reference")
@pytest.mark.pcc_gate(unavailable=None if (
    sys.platform.startswith("linux") and platform.machine() in {"x86_64","AMD64"}
    and shutil.which("rustc") and shutil.which("cc")
) else "requires Linux native rustc/system-linker reference")
def test_same_original_reference_value(tmp_path):
    # Separate unchanged library and reference observer, no token rewriting.
    source = tmp_path / "original.rs"
    source.write_text(SOURCE)
    library, binary = tmp_path / "liboriginal.rlib", tmp_path / "reference"
    observer = tmp_path / "observer.rs"
    observer.write_text('extern crate original; use std::io::{self,Write}; '
                        'fn main(){io::stdout().write_all(&original::answer().to_le_bytes()).unwrap();}')
    rustc = shutil.which("rustc")
    version = subprocess.run([rustc, "-vV"], check=True, capture_output=True, timeout=15)
    (tmp_path / "rustc-version.stdout").write_bytes(version.stdout)
    subprocess.run([rustc,"--edition=2021","--crate-name","original","--crate-type=rlib",
                    str(source),"-o",str(library)],check=True,capture_output=True,timeout=30)
    subprocess.run([rustc,"--edition=2021","--extern","original="+str(library),
                    str(observer),"-o",str(binary)],check=True,capture_output=True,timeout=30)
    actual = subprocess.run([str(binary)],check=True,capture_output=True,timeout=5)
    assert actual.stdout == (42).to_bytes(8, "little") and actual.stderr == b""
    assert source.read_text() == SOURCE


def test_non_exhaustive_foreign_type_does_not_acquire_a_closed_local_layout():
    raw = b"#[non_exhaustive] pub enum E{A,B} pub fn scalar()->u64{42}"
    spec = RustSourceDependency("provider","lib.rs",2021,TARGET,raw,sha256(raw).hexdigest())
    # An ordinary scalar export still crosses the existing independent
    # provider boundary. A foreign enum type does not.
    out = compile_rust_crate("lib.rs", {"lib.rs":"pub fn read()->u64{dep::scalar()}"},
                             crate_name="consumer", edition=2021, target_triple=TARGET,
                             extern_sources={"dep":spec})
    assert out.emit_object().startswith(b"\x7fELF")
    with pytest.raises(RustError, match="non-exhaustive foreign enum types require"):
        compile_rust_crate("lib.rs", {"lib.rs":"use dep::E; pub fn bad()->u64{0}"},
                           crate_name="consumer", edition=2021, target_triple=TARGET,
                           extern_sources={"dep":spec})


@pytest.mark.parametrize("source",(
    "#[non_exhaustive(x)] enum E{A}",
    "#[non_exhaustive] #[non_exhaustive] enum E{A}",
    "#[non_exhaustive] struct S{x:u64}",
    "#[non_exhaustive] fn f(){}",
    "enum E{#[non_exhaustive] V(u64)}",
))
def test_other_targets_and_payloads_stay_unimplemented(source):
    with pytest.raises(RustError):
        compile_rust(source, target_triple=TARGET)


def test_disabled_enum_marker_does_not_escape_cfg_selection():
    source = '#[cfg(windows)] #[non_exhaustive] enum Hidden{A} #[non_exhaustive] enum Visible{A}'
    parser = Parser(source, edition=2021, configuration=OwnedRustConfiguration(TARGET,2021,CfgOptions()))
    parser.parse()
    enum, = parser.enums
    assert enum.token.text == "Visible" and enum.non_exhaustive is not None
    assert not parser.conditional_items[0].enabled


def test_exact_pinned_find_msvc_tools_enum_marker_and_full_source_frontier():
    assert sha256(ARCHIVE.read_bytes()).hexdigest() == ARCHIVE_SHA
    with tarfile.open(ARCHIVE, "r:gz") as archive:
        prefix = "find-msvc-tools-0.1.14/"
        raws = {m.name[len(prefix):]: archive.extractfile(m).read() for m in archive.getmembers()
                if m.isfile() and m.name.startswith(prefix+"src/") and m.name.endswith(".rs")}
    assert len(raws) == 11 and sha256(raws["src/find_tools.rs"]).hexdigest() == SOURCE_SHA
    text = raws["src/find_tools.rs"].decode()
    start = text.index("#[derive(Debug, Clone)]\n#[non_exhaustive]")
    end = text.index("\n\nimpl AsRef<OsStr> for Env", start)
    # Exact original declaration component is neither edited nor presented as
    # a compiled dependency. The complete source map is separately attempted.
    source = text[start:end]
    parser = Parser(source, edition=2021, source_path="src/find_tools.rs")
    parser.parse()
    enum, = parser.enums
    assert enum.token.text == "Env" and enum.public is True
    assert [token.text for token,_ in enum.variants] == ["Owned","Arced"]
    assert source[slice(*enum.non_exhaustive.source_span)] == "#[non_exhaustive]"
    assert len(enum.derives) == 2
    with pytest.raises(RustError) as next_error:
        parse_crate_sources("src/lib.rs", {n:r.decode() for n,r in raws.items()},
                            crate_name="find_msvc_tools", edition=2021,
                            configuration=OwnedRustConfiguration(TARGET,2021,CfgOptions()))
    assert str(next_error.value) == "src/lib.rs: src/find_tools.rs: 210:27: unsupported Rust type 'impl'; references and traits are not implemented"
