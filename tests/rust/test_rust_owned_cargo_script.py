"""Linux native host scripts. No test confuses a control run with orjson."""
import hashlib
import platform
import sys

import pytest

from pcc.frontends.rust.cargo_package_sources import RootArchivePin
from pcc.frontends.rust.cargo_owned_script import ScriptStageError,run_locked_leaf_script
from scripts.ci_orjson_source_frontier import (
    PACKAGE_STORE,UPSTREAM_REVISION,UPSTREAM_TREE,UPSTREAM_TAR_SHA256,load_inputs,
    authenticated_package_sources,default_library_plan,
)
from tests.rust.test_rust_locked_cargo_build import _reg,_store

pytestmark=[pytest.mark.integration,pytest.mark.xdist_group(name='rust-owned-cargo-script')]
_native=sys.platform=='linux' and platform.machine().lower() in ('x86_64','amd64') and sys.maxsize==(1<<63)-1


def _script(tmp_path,source,*,timeout=1):
    store,pin,files=_store(tmp_path,"build='build.rs'\n",extra_root={'build.rs':_reg(source.encode())})
    return run_locked_leaf_script(store,pin,'primary',original_files=files,timeout=timeout)


def test_complete_unchanged_script_compiles_links_and_executes_the_actual_branch(tmp_path):
    source="""const VERSION: &'static str = env!("CARGO_PKG_VERSION");
fn twice(n:u32)->u32{n*2u32}
fn main(){let v=VERSION; if twice(21u32)!=42u32 {loop{}}}
"""
    if not _native:
        with pytest.raises(ScriptStageError,match="qualified static Linux"):
            _script(tmp_path,source)
        return
    positive=tmp_path/'positive';positive.mkdir()
    ok=_script(positive,source)
    assert ok.returncode==0 and ok.stdout==ok.stderr==b''
    assert len(ok.object_sha256)==len(ok.executable_sha256)==64 and ok.object_sha256!=ok.executable_sha256
    # One expected numeric value changes. The same genuine code, not an AST
    # evaluator or fabricated zero exit, must now enter its nonterminating loop.
    negative=tmp_path/'negative';negative.mkdir()
    with pytest.raises(ScriptStageError,match='execution: build-script timeout'):
        _script(negative,source.replace('42u32','43u32'),timeout=0.2)


@pytest.mark.parametrize('code,reason',[
    ('fn helper(){}','fn main'),
    ('fn main(x:i32){}','fn main'),
    ('fn main()->u32{42}','fn main'),
    ('fn main(){let x=env!("NOT_PROVIDED");}','NOT_PROVIDED'),
])
def test_no_script_abi_invention_or_stdout_from_source_text(tmp_path,code,reason):
    if not _native:
        with pytest.raises(ScriptStageError,match="qualified static Linux"):
            _script(tmp_path,code)
        return
    with pytest.raises(ScriptStageError,match=reason):
        _script(tmp_path,code)


@pytest.mark.parametrize('source,stdout',[
    ('fn main(){println!("cargo:rustc-cfg=not_executed");}',
     b'cargo:rustc-cfg=not_executed\n'),
    ('''fn twice(n:u32)->u32{n*2u32}
fn main(){
    if twice(21u32)!=42u32 {println!("cargo:rustc-cfg=not_executed");}
    else {println!("cargo:rustc-cfg=executed");}
}''', b'cargo:rustc-cfg=executed\n'),
], ids=['original-literal-stdout', 'actual-branch-not-source-text'])
def test_owned_build_script_output_is_observed_from_execution(tmp_path,source,stdout):
    # Owned println! now has a real std output writer. Keep the exact
    # former negative original and also require that actual branching
    # excludes the dead print, rather than extracting output from source.
    if not _native:
        with pytest.raises(ScriptStageError,match="qualified static Linux"):
            _script(tmp_path,source)
        return
    result=_script(tmp_path,source)
    assert result.source_path=='build.rs'
    assert result.source_sha256==hashlib.sha256(source.encode()).hexdigest()
    assert result.returncode==0 and result.stdout==stdout and result.stderr==b''
    assert len(result.object_sha256)==len(result.executable_sha256)==64
    assert result.object_sha256!=result.executable_sha256


def test_native_api_authenticates_archive_before_rust_or_machine_code(tmp_path):
    store,pin,files=_store(tmp_path,"build='build.rs'\n",extra_root={'build.rs':_reg(b'fn main(){}')})
    path=store/'upstream.tar.gz'
    path.write_bytes(path.read_bytes()+b'changed before execution')
    with pytest.raises(ScriptStageError) as e:
        run_locked_leaf_script(store,pin,'primary',original_files=files)
    assert e.value.stage==('source authentication' if _native else 'selection')


def test_locked_script_compilation_uses_its_actual_selected_package_features(tmp_path):
    source = '''
fn main() {
    #[cfg(feature = "default")] if true { println!("cargo:rustc-cfg=default_feature"); }
    #[cfg(feature = "selected")] if true { println!("cargo:rustc-cfg=selected_feature"); }
    #[cfg(feature = "inactive")] if true { println!("cargo:rustc-cfg=inactive_feature"); }
    #[cfg(not(feature = "inactive"))] if true { println!("cargo:rustc-cfg=not_inactive_feature"); }
}
'''
    store, pin, files = _store(tmp_path, "build='build.rs'\n[features]\ndefault=['selected']\nselected=[]\ninactive=[]\n",
                               extra_root={'build.rs': _reg(source.encode())})
    if not _native:
        with pytest.raises(ScriptStageError, match="qualified static Linux"):
            run_locked_leaf_script(store, pin, 'primary', original_files=files)
        return
    result = run_locked_leaf_script(store, pin, 'primary', original_files=files)
    assert result.source_sha256 == hashlib.sha256(source.encode()).hexdigest()
    assert result.package_namespace == 'target' and result.package_features == ('default', 'selected')
    assert result.record()['package_features'] == ['default', 'selected']
    assert result.returncode == 0 and result.stderr == b''
    assert result.stdout == (b'cargo:rustc-cfg=default_feature\n'
                             b'cargo:rustc-cfg=selected_feature\n'
                             b'cargo:rustc-cfg=not_inactive_feature\n')

def test_original_orjson_target_lexicon_leaf_passes_plan_bound_feature_predicates():
    # The original pinned dependency needs cfg(feature="std") before its
    # explicit alloc/std crate alias and generated host.rs handling.
    _, originals = load_inputs()
    closure = authenticated_package_sources(originals)
    plan = default_library_plan(closure)
    unit = next(unit for unit in plan.units
                if unit.unit.label() == 'host/target-lexicon/compile-build-script')
    package = closure.packages['target-lexicon']
    assert unit.features == ('default',) and not unit.externs and not unit.prerequisites
    assert unit.source_path == package.build_script == 'build.rs'
    assert hashlib.sha256(package.files[unit.source_path]).hexdigest() == (
        '678ba872ef2254e8901d6a00536f64d74d375d919f845113bd3ded709b6edb4a')
    pin = RootArchivePin(UPSTREAM_REVISION, UPSTREAM_TREE, UPSTREAM_TAR_SHA256,
                         'orjson-' + UPSTREAM_REVISION)
    if not _native:
        with pytest.raises(ScriptStageError, match="qualified static Linux"):
            run_locked_leaf_script(PACKAGE_STORE, pin, 'target-lexicon',
                                   namespace='host', original_files=originals)
        return
    # A new frontier, not a claim to compile/run the original dependency.
    # The actual selected not(feature="std") branch still needs owned alloc.
    with pytest.raises(ScriptStageError, match=r'build.rs: 14:14: external crate dependency loading') as caught:
        run_locked_leaf_script(PACKAGE_STORE, pin, 'target-lexicon',
                               namespace='host', original_files=originals)
    assert caught.value.stage == 'owned Rust compilation'
