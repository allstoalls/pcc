"""Selected worker sample producer tests; raw ABI mocked except native gates."""
import importlib
import json
from pathlib import Path

import pytest

from pcc.frontends.python.owned_runtime_build import runtime_modules

ROOT = Path(__file__).resolve().parents[2]
MODULE = 'pcc.frontends.c.passes.context'
INDEX = 0


def owner():
    return importlib.import_module('pcc.frontends.python.pipeline_worker_cpu_sampler')


def fixture(tmp_path, monkeypatch):
    path = tmp_path / 'worker.manifest'
    path.write_text('pcc.frontends.python.codegen_worker.v4\n')
    out = tmp_path / 'artifacts'; out.mkdir()
    manifest = dict(job_kind='codegen', assigned_indices=[INDEX], module_names=[MODULE],
                    ir_dir=str(out), ast_dir=str(tmp_path), exports_path=str(tmp_path/'exports'),
                    ir_scaffold_mode='on', checkpoint_root='')
    env = {'PCC_PROFILE_WORKER_CPU_PC':'1', 'PCC_PROFILE_WORKER_CPU_PC_MODULE':MODULE,
           'PCC_PROFILE_WORKER_CPU_PC_INDEX':'0', 'PCC_PROFILE_WORKER_CPU_PC_MANIFEST':str(path),
           'PCC_PROFILE_WORKER_CPU_PC_IMAGE_SHA256':'a'*64, 'PCC_PROFILE_WORKER_CPU_PC_SOURCE_COMMIT':'b'*40,
           'PCC_PROFILE_WORKER_CPU_PC_SOURCE_SHA256':'c'*64, 'PCC_PROFILE_WORKER_CPU_PC_MANIFEST_SHA256':'d'*64}
    for k,v in env.items(): monkeypatch.setenv(k,v)
    return path, manifest, out


def request(m, path, manifest, **changes):
    args = dict(native=True, ordinary=True, timing=True, handoff=False,
                target='x86_64-unknown-linux-gnu')
    args.update(changes)
    return m.prepare_request(str(path), manifest, **args)


@pytest.mark.parametrize('target,real', [('x86_64-unknown-linux-gnu',True),('amd64-linux-gnu',True),
    ('aarch64-unknown-linux-gnu',False),('x86_64-pc-windows-msvc',False),('arm64-apple-darwin',False)])
def test_exact_runtime_provider(target, real):
    names=runtime_modules(str(ROOT/'pcc/runtime'),target)
    assert names.count('freestanding_linux_worker_sampler')==int(real)
    assert names.count('freestanding_worker_cpu_sampler_unavailable')==int(not real)


def test_default_off_never_requests_or_reads_manifest(tmp_path, monkeypatch):
    path, manifest, out=fixture(tmp_path,monkeypatch)
    monkeypatch.delenv('PCC_PROFILE_WORKER_CPU_PC'); path.unlink()
    assert request(owner(),path,manifest) is None
    assert list(out.iterdir())==[]


@pytest.mark.parametrize('bad',['native','ordinary','timing','handoff','target','module','index','manifest','digest','version','multiple','closed','checkpoint','scaffold'])
def test_request_fail_closed(tmp_path,monkeypatch,bad):
    path,manifest,out=fixture(tmp_path,monkeypatch); change={}
    if bad in ('native','ordinary','timing'): change[bad]=False
    elif bad=='handoff': change[bad]=True
    elif bad=='target':change[bad]='aarch64-unknown-linux-gnu'
    elif bad=='module':monkeypatch.setenv('PCC_PROFILE_WORKER_CPU_PC_MODULE','wrong')
    elif bad=='index':monkeypatch.setenv('PCC_PROFILE_WORKER_CPU_PC_INDEX','00')
    elif bad=='manifest':monkeypatch.setenv('PCC_PROFILE_WORKER_CPU_PC_MANIFEST',str(path)+'x')
    elif bad=='digest':monkeypatch.setenv('PCC_PROFILE_WORKER_CPU_PC_IMAGE_SHA256','z'*64)
    elif bad=='version':path.write_text('pcc.frontends.python.codegen_worker.v5\n')
    elif bad=='multiple':manifest['assigned_indices']=[0,1]
    elif bad=='closed':manifest['closed_young_proof']={}
    elif bad=='checkpoint':manifest['checkpoint_root']='other'
    elif bad=='scaffold':manifest['ir_scaffold_mode']='off'
    assert request(owner(),path,manifest,**change) is None
    assert list(out.iterdir())==[]


class Generator:
    def __init__(self, events, exception=None): self.events=events; self.exception=exception
    def _generate_initial_module(self):
        self.events.append('generate')
        if self.exception is not None: raise self.exception
        return self


def model(m,monkeypatch,events, start=0, stop=3, dropped=0, pcs=(101,202,303)):
    def alloc(n): assert n==8192*8; events.append('alloc'); return 123
    def begin(buffer,count,period): assert (buffer,count,period)==(123,8192,2000000); events.append('start');return start
    def end(): events.append('stop');return stop
    def read(buffer,offset): assert events[-1] in ('drop','read'); events.append('read'); return pcs[offset//8]
    def drop():events.append('drop');return dropped
    def fatal(status):events.append('fatal');raise SystemExit(status)
    for k,v in dict(stack_alloc=alloc,_start=begin,_stop=end,_dropped=drop,load_i64=read,_fatal=fatal).items(): monkeypatch.setattr(m,k,v)


def test_success_exact_wire_after_restore(tmp_path,monkeypatch):
    m=owner();path,manifest,out=fixture(tmp_path,monkeypatch); r=request(m,path,manifest); assert r is not None
    events=[]; model(m,monkeypatch,events); gen=Generator(events)
    assert m.generate_sampled(gen,r) is gen
    assert events==['alloc','start','generate','stop','drop','read','read','read']
    [sample]=list(out.iterdir()); lines=sample.read_text().splitlines(); h=json.loads(lines[0])
    assert sample.name==f'worker-cpu-pc-0-{h["pid"]}.samples'
    assert h==dict(schema='pcc.worker-cpu-pc.v1',module=MODULE,index=0,pid=h['pid'],phase='frontend_generate',period_ns=2000000,
        capacity=8192,count=3,dropped=0,compiler_image_sha256='a'*64,source_commit='b'*40,source_sha256='c'*64,
        manifest_sha256='d'*64,status='ok',phase_complete=True)
    assert lines[1:]==['101','202','303']


@pytest.mark.parametrize('exception',[ValueError('original'),KeyboardInterrupt(),SystemExit(41)])
def test_exception_restores_no_publication(tmp_path,monkeypatch,exception):
    m=owner();path,manifest,out=fixture(tmp_path,monkeypatch); r=request(m,path,manifest); events=[];model(m,monkeypatch,events)
    with pytest.raises(type(exception)) as caught:m.generate_sampled(Generator(events,exception),r)
    assert caught.value is exception and events==['alloc','start','generate','stop'] and list(out.iterdir())==[]


@pytest.mark.parametrize('start,stop,dropped,pcs,expected,fatal',[
    (-3,3,0,(101,202,303),['alloc','start','generate'],False),
    (-100,3,0,(101,202,303),['alloc','start','fatal'],True),
    (0,-3,0,(101,202,303),['alloc','start','generate','stop'],False),
    (0,-100,0,(101,202,303),['alloc','start','generate','stop','fatal'],True),
    (0,8193,0,(),['alloc','start','generate','stop','fatal'],True),
    (0,3,1,(101,202,303),['alloc','start','generate','stop','drop'],False),
    (0,3,0,(101,0,303),['alloc','start','generate','stop','drop','read','read'],False),
])
def test_refusal_or_invalid_never_publishes(tmp_path,monkeypatch,start,stop,dropped,pcs,expected,fatal):
    m=owner();path,manifest,out=fixture(tmp_path,monkeypatch);r=request(m,path,manifest);events=[];model(m,monkeypatch,events,start,stop,dropped,pcs)
    gen=Generator(events)
    if fatal:
        with pytest.raises(SystemExit):m.generate_sampled(gen,r)
    else:assert m.generate_sampled(gen,r) is gen
    assert events==expected and list(out.iterdir())==[]


def test_collision_keeps_old_sample(tmp_path,monkeypatch):
    m=owner();path,manifest,out=fixture(tmp_path,monkeypatch);r=request(m,path,manifest)
    old=out/f'worker-cpu-pc-0-{r["pid"]}.samples';old.write_text('old')
    events=[];model(m,monkeypatch,events);gen=Generator(events)
    assert m.generate_sampled(gen,r) is gen
    assert old.read_text()=='old' and list(out.iterdir())==[old]


def test_selected_generation_route_refuses_pidx_sidecar():
    # Inspect the actual worker's single conditional, not a second copy of
    # its predicate: host cannot enter native-only sampling. The unrelated
    # actual native helper wrapper is exercised independently.
    import ast
    path = ROOT / 'pcc/frontends/python/pipeline_frontend_worker_execution.py'
    tree = ast.parse(path.read_text())
    routes = [node.test for node in ast.walk(tree) if isinstance(node, ast.If)
              and any(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                      and call.func.id == 'generate_sampled'
                      for statement in node.body for call in ast.walk(statement))]
    # The enclosing blocks can contain this call; only the actual branch
    # test has a worker_cpu_pc_request reference and direct emit flags.
    routes = [route for route in routes if {'worker_cpu_pc_request','native_object_output'} <=
              {name.id for name in ast.walk(route) if isinstance(name, ast.Name)}]
    assert len(routes) == 1
    condition = compile(ast.fix_missing_locations(ast.Expression(routes[0])), str(path), 'eval')
    ordinary = dict(worker_cpu_pc_request=object(), scoped_owner=True, emit_direct=True,
                    native_object_output=True, require_zero_direct_fallback=True,
                    validate_direct=False, emit_text_control=False, direct_passes=[],
                    indexed_sidecar_output=False)
    assert eval(condition, {}, ordinary)
    assert not eval(condition, {}, {**ordinary, 'indexed_sidecar_output': True})
    for key in ('scoped_owner','emit_direct','native_object_output','require_zero_direct_fallback'):
        assert not eval(condition, {}, {**ordinary,key:False})
    for key in ('validate_direct','emit_text_control','direct_passes'):
        assert not eval(condition, {}, {**ordinary,key:True})
    assert not eval(condition, {}, {**ordinary,'worker_cpu_pc_request':None})


def test_backend_phase_requires_actual_asm_selection(tmp_path,monkeypatch):
    m=owner();path,manifest,out=fixture(tmp_path,monkeypatch)
    monkeypatch.setenv('PCC_PROFILE_WORKER_CPU_PC_PHASE','backend_call')
    assert request(m,path,manifest) is None
    manifest['module_names']=['pcc.frontends.python.codegen.class_gen']
    monkeypatch.setenv('PCC_PROFILE_WORKER_CPU_PC_MODULE',manifest['module_names'][0])
    monkeypatch.setenv('PCC_PROFILE_WORKER_CPU_PC_OUTPUT_KIND','ASM')
    monkeypatch.setenv('PCC_DIRECT_INDEXED_NATIVE_OBJECT','0')
    r=request(m,path,manifest)
    assert r['phase']=='backend_call' and r['period_ns']==40000000
    monkeypatch.setenv('PCC_PROFILE_WORKER_CPU_PC_PHASE','unknown')
    assert request(m,path,manifest) is None


@pytest.mark.parametrize('problem',['','error','refused','restore-fatal'])
def test_backend_sample_actual_emitter_arguments_and_restore(tmp_path,monkeypatch,problem):
    from pcc.backend import target_objects
    m=owner();path,manifest,out=fixture(tmp_path,monkeypatch)
    manifest['module_names']=['pcc.frontends.python.codegen.class_gen']
    monkeypatch.setenv('PCC_PROFILE_WORKER_CPU_PC_MODULE',manifest['module_names'][0])
    monkeypatch.setenv('PCC_PROFILE_WORKER_CPU_PC_OUTPUT_KIND','ASM')
    monkeypatch.setenv('PCC_PROFILE_WORKER_CPU_PC_PHASE','backend_call')
    monkeypatch.setenv('PCC_DIRECT_INDEXED_NATIVE_OBJECT','0')
    r=request(m,path,manifest);events=[];model(m,monkeypatch,events,stop=-100 if problem=='restore-fatal' else 3)
    def begin(buffer,count,period):
        assert (buffer,count,period)==(123,8192,40000000)
        events.append('start')
        return -3 if problem=='refused' else 0
    monkeypatch.setattr(m,'_start',begin)
    module=object(); timing=object(); plans=object(); error=ValueError('original')
    def emitter(actual,*,optimize,stack_map_plans_out,phase_timing):
        assert actual is module and optimize is True and stack_map_plans_out is plans and phase_timing is timing
        events.append('emit')
        if problem=='error': raise error
        return 'exact emitted ASM'
    monkeypatch.setattr(target_objects,'emit_indexed_assembly',emitter)
    if problem=='error':
        with pytest.raises(ValueError) as caught:m.backend_asm_sampled(module,plans,timing,r)
        assert caught.value is error and events==['alloc','start','emit','stop']
    elif problem=='restore-fatal':
        with pytest.raises(SystemExit):m.backend_asm_sampled(module,plans,timing,r)
        assert events==['alloc','start','emit','stop','fatal']
    else:
        assert m.backend_asm_sampled(module,plans,timing,r)=='exact emitted ASM'
        assert events==(['alloc','start','emit'] if problem=='refused' else ['alloc','start','emit','stop','drop','read','read','read'])
    if problem: assert list(out.iterdir())==[]
    else:
        [sample]=list(out.iterdir());h=json.loads(sample.read_text().splitlines()[0])
        assert h['phase']=='backend_call' and h['period_ns']==40000000
