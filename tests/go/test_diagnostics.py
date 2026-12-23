"""Stable capability codes are not a replacement for Go validity checking.

Go specification: https://go.dev/ref/spec#Declarations_and_scope
https://go.dev/ref/spec#Types https://go.dev/ref/spec#Constants
https://go.dev/ref/spec#Run_time_panics https://go.dev/ref/spec#For_range
Each case is a complete original source file; a code names the first recognized
capability boundary, not a claim that the remainder of the program was checked.
"""
import hashlib
import json
import os
from pathlib import Path

import pytest

from pcc.frontends.go import GoDiagnostic, UnsupportedGo, compile_go, compile_go_packages
from pcc.frontends.go.diagnostics import UNIMPLEMENTED_FEATURES
from tests.go.owned_execution import Execution, compile_owned, compile_reference, run, write_artifact
from tests.go.test_execution import forbid_external_compiler, units


def original(declarations='', body=''):
    return 'package main;\n' + declarations + '\nfunc main(){' + body + '}\n'


CASES = [
    ('package-initialization', original('func init(){}')),
    ('package-initialization', original('func f()int{return 1};var x=f()')),
    ('dot-imports', 'package main;import . "local";func main(){}'),
    ('slice-storage', original('func f(x []int){}')),
    ('local-type-declarations', original(body='type T int')),
    ('embedded-fields', original('type Base int;type T struct{Base}')),
    ('struct-tags', original('type T struct{x int `tag`}')),
    # Retain the historical source/position; this implemented original is
    # positively compiled/executed in test_pointer_methods.GRADUATED.
    ('pointer-receivers', original('type T int;func(t *T)f(){}')),
    ('pointer-escape', original(body='x:=1;p:=&x;{y:=2;p=&y};_=p')),
    ('pointer-signatures', original('func f(p *int)*int{return p}')),
    ('pointer-storage', original('type T struct{P *int}')),
    ('pointer-nil', original(body='var p *int;_=*p')),
    ('pointer-iteration-identity', original(body='for i:=0;i<2;i++{p:=&i;_=p}')),
    ('pointer-composite-address', original(body='p:=&[1]int{2};_=p')),
    ('pointer-conversions', original('type A int', 'var x A;p:=&x;q:=(*int)(p);_=q')),
    ('pointer-switch', original(body='x:=1;p:=&x;switch p{case nil:}')),
    ('predeclared-shadowing', original('var int=3')),
    ('blank-type-declarations', original('type _ int')),
    ('blank-function-declarations', original('func _(){}')),
    ('blank-package-variables', original('var _=3')),
    ('blank-method-declarations', original('type T int;func(t T)_(){}')),
    ('blank-struct-fields', original('type T struct{_ int}')),
    ('interface-types', original('func f(x any){}')),
    # `func f(x float64){}` moved to tests/go/test_floating_types.py.
    ('floating-types', original(body='println(1.5)')),
    ('complex-types', original('func f(x complex128){}')),
    ('array-element-types', original('var x [1]string')),
    ('array-element-types', original('var x [1][1]int')),
    ('array-element-types', original('type T struct{x int};var x [1]T')),
    ('method-values', original('type T int;func(t T)f(){}', 'var t T;_=t.f')),
    ('function-values', original(body='f:=func()int{return 1};_=f')),
    ('function-values', original('func f(g func()int)int{return 1}')),
    ('defer', original('func f(){}', 'defer f()')),
    ('defer', original(body='defer println(1)')),
    ('owned-runtime-surface', 'package main;\nimport "runtime"\nfunc main(){_ = runtime.GOOS}\n'),
    ('dynamic-string-conversion', original('func f(x int)string{return string(x)}')),
    ('dynamic-string-concatenation', original('func f(a,b string)string{return a+b}')),
    ('division-panic', original('func f(a,b int)int{return a/b}')),
    ('negative-shift-panic', original('func f(a,b int)int{return a<<b}')),
    ('string-bounds-panic', original('func choose(a string)string{return a};func f(a string,i int)byte{return choose(a)[i]}')),
    ('array-bounds-panic', original('func f(a [2]int,i int)int{return a[i]}')),
    ('aggregate-comparison', original(body='var a [1]int;_=a==a')),
    ('aggregate-switch', original(body='var a [1]int;switch a{case a:}')),
    # The exact former integer-range original graduates in test_integer_range;
    # pointer-to-array original is retained for its positive range obligations.
    ('non-array-range', original('func f(p *[2]int){for range p{}}')),
    ('non-array-range', original(body='for range "abc"{}')),
    ('limit-function-arity', original('func f('+','.join('a'+str(i)+' int' for i in range(257))+'){}')),
    ('limit-string-bytes', original('const x="'+'a'*(1048576+1)+'"')),
    ('limit-constant-precision', original('const x='+str(1<<4097))),
    ('limit-type-expansion', original(';'.join('type T'+str(i)+' T'+str(i+1) for i in range(34))+';type T34 int')),
    ('limit-array-elements', original('var a [4097]int')),
    ('limit-struct-fields', original('type T struct{'+ ';'.join('x'+str(i)+' int' for i in range(257))+'}')),
    ('limit-record-layout', original('type T struct{a [4096]int;b int}')),
    ('builtin-io', original('func f(p *int){print(p)}')),
    ('generic-boundaries', original('func f[T ~int](x T)T{return x}')),
    ('limit-generic-instances', original('func f[T any](x T)T{return x}',
        ';'.join('_=f(['+str(n)+']int{})' for n in range(129)))),
    ('linkname-directives', 'package main\nimport _ "unsafe"\n//go:linkname X\nvar X int\nfunc main(){}\n'),
    ('unsafe-operations', 'package main;import "unsafe";func main(){_=unsafe.Sizeof(0)}'),
    ('local-type-declarations', original('func F[T any](){type L struct{}}')),
    ('map-storage', original('type T struct{Values map[string]float64}')),
    ('goroutines', original('func f(){}', 'go f()')),
    ('channel-storage', original(body='_ = make(chan bool)')),
    ('select', original(body='select {}')),
    ('external-function-owner', original('func External()')),
    # No supplied package defines dep.X (test_linkname_link).
    ('linkname-directives', 'package main\nimport _ "unsafe"\n//go:linkname X dep.X\nvar X int\nfunc main(){}\n'),
    # A string seen through an unsafe.Pointer still has no provenance contract.
    ('unsafe-operations', 'package main;import "unsafe";func main(){s:="a";_=unsafe.Pointer(&s)}'),
]


# Implemented boundaries are no longer unsupported obligations. Keep every
# remaining original and its legacy name-index ID exactly; no skip/xfail or
# filtering of a test result. Both exact originals have positive/native/
# official-reference obligations in their corresponding feature tests.
GRADUATED_FUNCTION_TYPE_CASE = ('function-values', original('func f(g func()int)int{return 1}'))
GRADUATED_LOCAL_TYPE_CASE = ('local-type-declarations', original(body='type T int'))
GRADUATED_RECEIVER_CASE = ('pointer-receivers', original('type T int;func(t *T)f(){}'))
GRADUATED_ARRAY_RANGE_CASE = ('non-array-range', original('func f(p *[2]int){for range p{}}'))
GRADUATED_STRING_RANGE_CASE = ('non-array-range', original(body='for range "abc"{}'))
GRADUATED_POINTER_SWITCH_CASE = ('pointer-switch', original(body='x:=1;p:=&x;switch p{case nil:}'))
GRADUATED_STRUCT_TAG_CASE = ('struct-tags', original('type T struct{x int `tag`}'))
GRADUATED_BLANK_FUNCTION_CASE = ('blank-function-declarations', original('func _(){}'))
GRADUATED_BLANK_TYPE_CASE = ('blank-type-declarations', original('type _ int'))
GRADUATED_RECORD_ARRAY_CASE = ('array-element-types', original('type T struct{x int};var x [1]T'))
GRADUATED_AGGREGATE_CASES = (
    ('aggregate-comparison', original(body='var a [1]int;_=a==a')),
    ('aggregate-switch', original(body='var a [1]int;switch a{case a:}')),
)
# Linux targets now check a dynamic divisor at run time (test_runtime_error_panics);
# other targets reach the builtin-io target boundary of the terminal panic.
GRADUATED_DIVISION_CASE = ('division-panic', original('func f(a,b int)int{return a/b}'))
# Package init functions run before main.main in test_package_init.
GRADUATED_INIT_FUNCTION_CASE = ('package-initialization', original('func init(){}'))
# The one-name form exports X and keeps its storage (test_linkname_directives).
GRADUATED_LINKNAME_CASE = ('linkname-directives',
                           'package main\nimport _ "unsafe"\n//go:linkname X\nvar X int\nfunc main(){}\n')
# Package unsafe is implemented (test_unsafe_operations).
GRADUATED_UNSAFE_CASE = ('unsafe-operations', 'package main;import "unsafe";func main(){_=unsafe.Sizeof(0)}')
RETIRED_DOT_IMPORT_CASE = ('dot-imports', 'package main;import . "local";func main(){}')
# Exact historical input/index retained. It now reaches missing supplied source
# (or unused import with that source), not positive program acceptance.
RETIRED_CASES = (RETIRED_DOT_IMPORT_CASE,)
# The original pointer-switch bytes move to positive/same-input obligations in
# test_pointer_switches, not to a skip or a reclassified historical result.
GRADUATED_SIGNED_SHIFT_CASE = ('negative-shift-panic', original('func f(a,b int)int{return a<<b}'))
GRADUATED_CASES = (GRADUATED_SIGNED_SHIFT_CASE, GRADUATED_RECEIVER_CASE, GRADUATED_ARRAY_RANGE_CASE,
                  GRADUATED_POINTER_SWITCH_CASE, GRADUATED_STRING_RANGE_CASE,
                  GRADUATED_STRUCT_TAG_CASE, GRADUATED_BLANK_FUNCTION_CASE, GRADUATED_BLANK_TYPE_CASE,
                  GRADUATED_RECORD_ARRAY_CASE, *GRADUATED_AGGREGATE_CASES, GRADUATED_DIVISION_CASE,
                  GRADUATED_LOCAL_TYPE_CASE, GRADUATED_FUNCTION_TYPE_CASE,
                  GRADUATED_INIT_FUNCTION_CASE, GRADUATED_LINKNAME_CASE, GRADUATED_UNSAFE_CASE)
assert all(CASES.count(case) == 1 for case in GRADUATED_CASES)
assert all(CASES.count(case) == 1 for case in RETIRED_CASES)
ACTIVE_CASES = [(i, name, text) for i, (name, text) in enumerate(CASES)
                if (name, text) not in GRADUATED_CASES + RETIRED_CASES]


@pytest.mark.parametrize('suffix,source', [(name, text) for _, name, text in ACTIVE_CASES],
                         ids=[name+'-'+str(i) for i, name, _ in ACTIVE_CASES])
def test_capability_codes_are_explicit_source_located_and_fail_before_ir(suffix, source, monkeypatch):
    from pcc.frontends.go.lowering import Lowerer
    monkeypatch.setattr(Lowerer,'lower',lambda *a:pytest.fail('unimplemented capability reached IR'))
    with pytest.raises(UnsupportedGo) as caught:
        compile_go(source,filename='original.go')
    error=caught.value;code='go.unsupported.'+suffix
    assert isinstance(error,GoDiagnostic) and error.kind=='unsupported'
    assert error.code==code and error.feature_id==UNIMPLEMENTED_FEATURES[code]
    assert error.filename=='original.go' and error.line>=1 and error.column>=1
    assert str(error).endswith('['+code+']') and error.message in str(error)


@pytest.mark.parametrize('source', [
    original('type init int'), original(body='_="x"-"y"'),
    original(body='_=1[0]'), original(body='for range true{}'),
    original('func f()(int,int){return 1,2}', 'for range f(){}'),
    original(body='_=missing'), original(body='_=1/0'),
    original(body='_=1<<-1'), original('var x comparable'),
    original(body='@'), original(body='if {}'),
])
def test_invalid_source_is_not_labeled_as_an_unimplemented_feature(source):
    with pytest.raises(GoDiagnostic) as caught:compile_go(source)
    assert not isinstance(caught.value,UnsupportedGo)
    assert caught.value.code is None and caught.value.feature_id is None and caught.value.kind=='unclassified'


def test_uncoded_legacy_capability_is_not_misclassified_as_invalid_source():
    # The exact old panic original graduates in test_builtin_io. General
    # recovery/unwinding is still a valid, uncoded legacy capability gap.
    with pytest.raises(GoDiagnostic, match='unsupported builtin recover') as caught:
        compile_go(original(body='recover()'))
    assert not isinstance(caught.value, UnsupportedGo)
    assert caught.value.code is None and caught.value.kind == 'unclassified'


GRADUATED_STATIC_BLANK_IMPORT = {
    'main': (('main.go', 'package main;import _ "local";func main(){}'),),
    'local': (('lib.go', 'package local;const X=3'),),
}


def test_import_capability_codes_are_file_graph_boundaries():
    for alias,suffix in [('int','predeclared-shadowing')]:
        packages={'main':(('main.go','package main;import '+alias+' "local";func main(){}'),),
                  'local':(('lib.go','package local;const X=3'),)}
        with pytest.raises(UnsupportedGo) as caught:compile_go_packages(packages)
        assert caught.value.code=='go.unsupported.'+suffix


TARGET_LIMITED_CASES = ((GRADUATED_SIGNED_SHIFT_CASE, "arm64-apple-darwin"),)


@pytest.mark.parametrize("case,target", TARGET_LIMITED_CASES)
def test_platform_limited_capability_has_an_exact_unqualified_witness(case, target):
    name, source = case
    with pytest.raises(UnsupportedGo) as caught:
        compile_go(source, filename="platform.go", target_triple=target)
    assert caught.value.code == "go.unsupported." + name
    assert caught.value.filename == "platform.go" and caught.value.line > 0


def test_registry_has_no_unused_codes_and_every_code_has_one_canonical_feature():
    expected=({'go.unsupported.'+name for _,name,_ in ACTIVE_CASES}
              | {'go.unsupported.'+case[0] for case, _ in TARGET_LIMITED_CASES})
    assert expected==set(UNIMPLEMENTED_FEATURES)
    assert len(set(UNIMPLEMENTED_FEATURES.values()))==len(UNIMPLEMENTED_FEATURES)
    with pytest.raises(ValueError,match='unknown Go capability'):
        UnsupportedGo(None,'invented.code','not a known capability')


def test_registry_and_feature_ledger_are_bijective_and_source_hash_bound():
    root=Path(__file__).resolve().parents[2]
    ledger=json.loads((root/'specs/features/go.json').read_text())
    records={row['code']:row for row in ledger['diagnostics']['codes']}
    features={row['id']:row for row in ledger['features']}
    assert set(records)==set(UNIMPLEMENTED_FEATURES)
    for code,feature in UNIMPLEMENTED_FEATURES.items():
        row=records[code];assert row['feature_id']==feature
        assert features[feature]['status']=='explicitly_unimplemented'
        assert code in features[feature]['diagnostics'] and features[feature]['chapter_ids']
        assert hashlib.sha256((root/row['source']['path']).read_bytes()).hexdigest()==row['source']['sha256']


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_complete_diagnostic_control_has_independent_full_width_native_result(tmp_path, monkeypatch):
    with monkeypatch.context() as denied:
        forbid_external_compiler(denied)
        artifact=compile_owned(units(('diagnostic_control.go',)),observe_entry=('Value',()))
    binary=tmp_path/'control-native';write_artifact(artifact,binary);actual=run(binary)
    raw=(0xfedcba9876543210).to_bytes(8,'little')
    (tmp_path/'raw-diagnostic-observation.json').write_text(json.dumps({'source_sha256':hashlib.sha256(units(('diagnostic_control.go',))[0][1].encode()).hexdigest(),'executable_sha256':hashlib.sha256(artifact.executable).hexdigest(),'stdout_hex':actual.stdout.hex(),'stderr_hex':actual.stderr.hex(),'returncode':actual.returncode,'expected_hex':raw.hex()},indent=2)+'\n')
    assert actual==Execution(0,raw,b'')


@pytest.mark.integration
@pytest.mark.pcc_gate(env='PCC_GO_REFERENCE')
@pytest.mark.xdist_group(name='go-reference')
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_same_complete_control_program_matches_official_raw_process_streams(tmp_path, monkeypatch):
    originals=units(('diagnostic_control.go',))
    with monkeypatch.context() as denied:
        forbid_external_compiler(denied);artifact=compile_owned(originals)
    native=tmp_path/'control-main';write_artifact(artifact,native)
    reference=compile_reference(originals,tmp_path/'reference',compiler=os.environ['PCC_GO_REFERENCE'],cache=os.environ['PCC_GO_REFERENCE_CACHE'])
    values=[]
    for owner,binary in [('pcc',native),('reference',reference)]:
        actual=run(binary);values.append(actual)
        (tmp_path/(owner+'.stdout')).write_bytes(actual.stdout);(tmp_path/(owner+'.stderr')).write_bytes(actual.stderr)
        (tmp_path/(owner+'.execution.json')).write_text(json.dumps({'binary':str(binary),'binary_sha256':hashlib.sha256(binary.read_bytes()).hexdigest(),'returncode':actual.returncode,'stdout_hex':actual.stdout.hex(),'stderr_hex':actual.stderr.hex(),'input_sha256':hashlib.sha256(originals[0][1].encode()).hexdigest()},indent=2)+'\n')
    assert values[0]==values[1]==Execution(0,b'',b'')
    assert (reference.parent/'diagnostic_control.go').read_bytes()==originals[0][1].encode()
