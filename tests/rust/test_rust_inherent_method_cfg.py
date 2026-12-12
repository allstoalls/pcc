"""Method cfg selection uses actual owned/checked configuration, not dead syntax bypass."""
from hashlib import sha256
from pathlib import Path
import subprocess
import tarfile

import pytest

from pcc.frontends.rust import CfgOptions, RustError, TargetPlatformFacts, compile_rust
from pcc.frontends.rust.configuration import OwnedRustConfiguration
from pcc.frontends.rust.syntax import Parser

TARGET = "x86_64-unknown-linux-gnu"
ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "projects/orjson-3.13.0-build-sources/registry/find-msvc-tools-0.1.14.crate"
ARCHIVE_SHA = "aedcfb3409746eddb02b9e19ebda1c3394f759a152e48ee875a0844d1b955484"
SOURCE_SHA = "62862c642802e52167a1d916538cfd165e088bda9bce851522da4405af3b2d4b"


@pytest.fixture(autouse=True)
def no_external_tool(monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("external tool in owned method cfg"))


def _parse(source, cfg=None):
    context = None if cfg is None else OwnedRustConfiguration(TARGET, 2021, cfg)
    parser = Parser(source, edition=2021, source_path="original.rs", configuration=context)
    tokens = tuple(parser.tokens)
    funcs = parser.parse()
    assert all(current is original for current, original in zip(parser.tokens, tokens))
    return parser, funcs


@pytest.mark.parametrize("enabled", (False, True))
def test_inherent_method_cfg_emits_only_the_selected_overload(enabled):
    cfg = CfgOptions(cfg=('feature="hot"',) if enabled else ())
    prefix = "struct S { x: i32 }\nimpl S {\n"
    hot = "/// hot method\n#[cfg(feature=\"hot\")]\n#[inline]\nfn get(&self)->i32 { self.x + 1 }"
    cold = "#[cfg(not(feature=\"hot\"))]\n/// cold method\nfn get(&self)->i32 { self.x }"
    suffix = "\n}\npub fn answer()->i32 { let s = S{x:41}; s.get() }"
    source = prefix + hot + "\n" + cold + suffix
    parser, funcs = _parse(source, cfg)
    methods = [f for f in funcs if f.implementation is not None]
    assert len(methods) == 1 and methods[0].token.text == "get"
    assert len(methods[0].inline_attributes) == int(enabled)
    assert [item.enabled for item in parser.conditional_items] == [enabled, not enabled]
    assert [source[slice(*item.source_span)] for item in parser.conditional_items] == [hot, cold]
    assert all(item.item and len(item.item) == 1 for item in parser.conditional_items)
    assert len(parser.item_cfg_syntax) == 2
    selected = hot.replace('#[cfg(feature="hot")]\n', '') if enabled else cold.replace('#[cfg(not(feature="hot"))]\n', '')
    chosen = compile_rust(source, target_triple=TARGET, cfg=cfg)
    expected = compile_rust(prefix + selected + suffix, target_triple=TARGET)
    assert str(chosen.module) == str(expected.module)
    assert chosen.emit_object() == expected.emit_object()
    assert [item.enabled for item in chosen.conditional_items] == [enabled, not enabled]


def test_original_find_msvc_tools_inherent_method_cfg_metadata():
    # Authenticated original slice, not an edited upstream method or a crate
    # success claim. The full original dependency still needs std/other owners.
    assert sha256(ARCHIVE.read_bytes()).hexdigest() == ARCHIVE_SHA
    with tarfile.open(ARCHIVE, "r:gz") as archive:
        raw = archive.extractfile("find-msvc-tools-0.1.14/src/find_tools.rs").read()
    assert sha256(raw).hexdigest() == SOURCE_SHA
    text = raw.decode()
    start = text.index("enum TargetArch {")
    end = text.index("\n#[derive(Debug, Clone)]", start)
    source = text[start:end]
    parser, funcs = _parse(source, CfgOptions())
    assert [f.token.text for f in funcs] == ["new"]
    item, = parser.conditional_items
    assert not item.enabled and item.attributes[0].syntax.predicate.name == "windows"
    assert item.item[0].token.text == "as_vs_arch"
    assert source[slice(*item.source_span)].startswith("#[cfg(windows)]")
    assert "fn as_vs_arch(&self) -> &'static str" in source[slice(*item.source_span)]


@pytest.mark.parametrize("body,diagnostic,cfg", (
    ("#[cfg(windows)] fn bad(&self)->i32 { let = 1; 0 }", None, CfgOptions()),
    ("#[cfg(windows)] #[unimplemented] fn bad(&self)->i32 { 1 }", None, CfgOptions()),
    ("#[cfg()] fn bad(&self)->i32 { 1 }", "exactly one", CfgOptions()),
    ("#[cfg(windows)] fn bad(&self)->i32 { 1 }", "cfg requires an actual", None),
    ("#[cfg(windows)] fn bad(&self)->i32 { 1 }", "target-platform-only", TargetPlatformFacts()),
    ("#[cfg(windows)] fn bad(&self)->i32 { 1 }", "cfg requires an actual", True),
))
def test_inherent_method_cfg_fails_closed_on_bad_or_missing_ownership(body, diagnostic, cfg):
    source = "struct S { x:i32 } impl S { " + body + " }"
    if cfg is True:
        parser = Parser(source, rustc_check=True)
        with pytest.raises(RustError, match=diagnostic):
            parser.parse()
        return
    with pytest.raises(RustError, match=diagnostic):
        _parse(source, cfg)


def test_inherent_method_cfg_does_not_extend_trait_associated_items():
    source = "struct S {x:i32} trait T { fn f(&self)->i32; } impl T for S { #[cfg(windows)] fn f(&self)->i32{1} }"
    with pytest.raises(RustError):
        _parse(source, CfgOptions())


def test_inherent_method_cfg_does_not_retire_active_semantic_errors():
    source = 'struct S {x:i32} impl S { #[cfg(feature="broken")] fn bad(&self)->Missing { self.x } } pub fn answer()->i32{42}'
    inactive = compile_rust(source, target_triple=TARGET, cfg=CfgOptions())
    assert inactive.emit_object().startswith(b"\x7fELF")
    assert not inactive.conditional_items[0].enabled
    with pytest.raises(RustError):
        compile_rust(source, target_triple=TARGET, cfg=CfgOptions(cfg=('feature="broken"',)))


def test_inherent_method_cfg_multiple_predicates_retain_all_and_require_conjunction():
    source = 'struct S {x:i32} impl S { #[cfg(all())] #[cfg(any())] fn omitted(&self)->i32{1} #[cfg(all())] fn keep(&self)->i32{2} }'
    parser, methods = _parse(source, CfgOptions())
    assert [f.token.text for f in methods] == ["keep"]
    assert [tuple(a.enabled for a in item.attributes) for item in parser.conditional_items] == [(True, False), (True,)]
    assert len(parser.item_cfg_syntax) == 3


@pytest.mark.parametrize("body", (
    '#[cfg(windows)] const VALUE:i32=1;',
    '#[cfg(windows)] type T=i32;',
    '#[cfg(all())] fn same(&self)->i32{1} #[cfg(all())] fn same(&self)->i32{2}',
))
def test_inherent_method_cfg_never_waives_other_item_or_duplicate_method_contracts(body):
    with pytest.raises(RustError):
        compile_rust('struct S {x:i32} impl S { ' + body + ' }', target_triple=TARGET, cfg=CfgOptions())
