"""Model scheduler authority with real V4 manifest and immutable file bytes."""
import hashlib
import importlib
import json
from pathlib import Path

import pytest

from pcc.frontends.python.pipeline_frontend_workers import write_worker_manifest
from tests.python.test_worker_cpu_pc_sampling import fixture as sampler_fixture, request, owner as sampler

MODULE='pcc.frontends.python.codegen.class_gen'
PREFIX='PCC_STAGE2_WORKER_CPU_ASM'

def owner():
    return importlib.import_module('pcc.frontends.python.pipeline_worker_cpu_asm_capture')

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def inputs(tmp_path,monkeypatch):
    inp=tmp_path/'original'; inp.mkdir()
    art=inp/'artifacts'; art.mkdir()
    ast=inp/'ast'; ast.mkdir()
    source=inp/'class_gen.py'; source.write_text('class Example: pass\n')
    exports=inp/'exports.json'; exports.write_text('{}')
    astfile=ast/'module_0.json';astfile.write_text('{"test":"model"}')
    manifest=inp/'worker.manifest';result=inp/'worker.tsv'
    write_worker_manifest(str(manifest),str(result),str(art),str(exports),str(ast),[str(source)],[MODULE],[0],entry_module=MODULE,sibling_inits=(),ir_scaffold_mode='on',verbose=True)
    directory=tmp_path/'capture'
    image=tmp_path/'pcc1';image.write_bytes(b'model executable')
    for k,v in {'DIR':str(directory),'IMAGE':str(image),'IMAGE_SHA256':'a'*64,'SOURCE_COMMIT':'b'*40,'SOURCE_SHA256':'c'*64}.items():
        monkeypatch.setenv(PREFIX+'_'+k,v)
    argv=[str(image),'--pcc-python-multi-codegen-worker',str(manifest)]
    vector=['PCC_DIRECT_INDEXED_NATIVE_OBJECT=0','PCC_DIRECT_INDEXED_KERNEL_EMIT=1','PCC_PY_FRONTEND_WORKER_TIMING=1']
    task={'diagnostic_phase':'codegen','diagnostic_modules':[MODULE],'diagnostic_indices':[0],
          'source_identity':'|'.join(sha(x) for x in (manifest,source,astfile,exports))}
    return directory,argv,vector,task,art,result,source

def completed(art,result,pid=42):
    (art/'module_0.direct.s').write_text('ordinary exact model ASM\n')
    result.write_text('OK\t0\t'+MODULE+'\t0\t0\t0\t'+str(art/'module_0.ll')+'\t1\t2\t3\tASM\t'+str(art/'module_0.direct.s')+'\n')
    h=dict(schema='pcc.worker-cpu-pc.v1',module=MODULE,index=0,pid=pid,phase='frontend_generate',period_ns=20000000,capacity=8192,count=1,dropped=0,compiler_image_sha256='a'*64,source_commit='b'*40,source_sha256='c'*64,manifest_sha256=sha(art.parent/'worker.manifest'),status='ok',phase_complete=True)
    basename=f'worker-cpu-pc-0-{pid}.samples'
    (art/basename).write_text(json.dumps(h)+'\n123\n')
    (art/(basename+'.asm-zero')).write_text('0\n')

def test_exact_parent_terminal_capture(tmp_path,monkeypatch):
    d,argv,vec,task,art,result,_=inputs(tmp_path,monkeypatch);m=owner()
    state=m.prepare([task],[(argv,vec)],native=True)
    new=m.bind_start(state,0,argv,vec,'d'*64,0)
    assert 'PCC_PROFILE_WORKER_CPU_PC_OUTPUT_KIND=ASM' in new
    assert 'PCC_DIRECT_INDEXED_NATIVE_OBJECT=0' in new
    m.note_started(state,0,42,'d'*64)
    completed(art,result)
    m.retire(state,0,42,'d'*64)
    receipt=json.loads((d/'terminal.json').read_text())
    assert receipt['schema']=='pcc.worker-cpu-pc-asm-terminal.v1'
    assert receipt['pid']==42 and receipt['attempt_token']=='d'*64 and receipt['artifact_kind']=='ASM'
    for row in receipt['files'].values():
        assert sha(d/row['name'])==row['sha256']

@pytest.mark.parametrize('bad',['other-pid','other-token','retry','changed-input','wrong-result','missing-zero','missing-sample','wrong-sample-count','wrong-period','oversize','collision'])
def test_refuses_wrong_attempt_or_output(tmp_path,monkeypatch,bad):
    d,argv,vec,task,art,result,source=inputs(tmp_path,monkeypatch);m=owner()
    state=m.prepare([task],[(argv,vec)],native=True)
    m.bind_start(state,0,argv,vec,'d'*64,1 if bad=='retry' else 0)
    m.note_started(state,0,42,'d'*64)
    completed(art,result)
    if bad=='changed-input':source.write_text('changed')
    elif bad=='wrong-result':result.write_text('ERR\n')
    elif bad=='missing-zero':(art/'worker-cpu-pc-0-42.samples.asm-zero').unlink()
    elif bad=='missing-sample':(art/'worker-cpu-pc-0-42.samples').unlink()
    elif bad=='wrong-sample-count':
        p=art/'worker-cpu-pc-0-42.samples';p.write_text(p.read_text()+'124\n')
    elif bad=='wrong-period':
        p=art/'worker-cpu-pc-0-42.samples';lines=p.read_text().splitlines();h=json.loads(lines[0]);h['period_ns']=2000000
        p.write_text(json.dumps(h)+'\n'+'\n'.join(lines[1:])+'\n')
    elif bad=='oversize':monkeypatch.setattr(m,'MAX_CAPTURE_BYTES',5)
    elif bad=='collision':
        d.mkdir(); (d/'terminal.json').write_text('old')
    m.retire(state,0,43 if bad=='other-pid' else 42,'e'*64 if bad=='other-token' else 'd'*64)
    assert not (d/'terminal.json').exists() or (d/'terminal.json').read_text()=='old'

def test_default_off_and_non_native_never_request(tmp_path,monkeypatch):
    d,argv,vec,task,art,result,source=inputs(tmp_path,monkeypatch);m=owner()
    assert m.prepare([task],[(argv,vec)],native=False) is None
    monkeypatch.delenv(PREFIX+'_DIR')
    assert m.prepare([task],[(argv,vec)],native=True) is None
    assert not d.exists()

def test_asm_selection_is_explicit_and_class_gen_only(tmp_path,monkeypatch):
    p,manifest,_=sampler_fixture(tmp_path,monkeypatch)
    monkeypatch.setenv('PCC_PROFILE_WORKER_CPU_PC_OUTPUT_KIND','ASM')
    monkeypatch.setenv('PCC_DIRECT_INDEXED_NATIVE_OBJECT','0')
    assert request(sampler(),p,manifest) is None
    manifest['module_names']=[MODULE];monkeypatch.setenv('PCC_PROFILE_WORKER_CPU_PC_MODULE',MODULE)
    selected=request(sampler(),p,manifest)
    assert selected['asm'] is True and selected['period_ns']==20000000
    monkeypatch.setenv('PCC_DIRECT_INDEXED_NATIVE_OBJECT','1')
    assert request(sampler(),p,manifest) is None

@pytest.mark.parametrize('bad',['ok','wrong-pid','wrong-count','nonzero-exit','incomplete-resource','off'])
def test_actual_pool_parent_terminal_authority(tmp_path,monkeypatch,bad):
    import shlex
    import subprocess
    from pcc.frontends.python import worker_process_pool as pool
    from pcc.frontends.python import worker_resource_plan as policy
    from pcc.frontends.python import pipeline_frontend_workers as workers
    d,argv,vec,task,art,result,_=inputs(tmp_path,monkeypatch)
    task.update({'class':'fixture','inputs':[1],'estimate_bytes':128*1024**2,
                 'report_path':str(tmp_path/'rss'),'restartable':True})
    monkeypatch.delenv(policy.TREE_STATE_ENV,raising=False)
    monkeypatch.setattr(workers,'_coordinator_rss_bytes',lambda:1024**2)
    monkeypatch.setattr(pool,'_poll_resource_worker',lambda pid: 3 if bad=='nonzero-exit' else 0)
    monkeypatch.setattr(pool,'_retire_resource_worker',lambda pid:None)
    monkeypatch.setattr(pool,'_stop_resource_worker',lambda pid:None)
    monkeypatch.setattr(pool.time,'sleep',lambda value:None)
    monkeypatch.setattr(policy,'read_worker_resource',lambda *args: ('live' if bad=='incomplete-resource' else 'complete',10,20))
    def start(specs,index):
        actual,vector=specs[index]
        assert actual==argv
        assert ('PCC_PROFILE_WORKER_CPU_PC_OUTPUT_KIND=ASM' in vector)==(bad!='off')
        completed(art,result,43 if bad=='wrong-pid' else 42)
        if bad=='wrong-count':
            sample=art/'worker-cpu-pc-0-42.samples';sample.write_text(sample.read_text()+'124\n')
        return 42
    monkeypatch.setattr(pool,'_start_resource_worker',start)
    if bad=='off':monkeypatch.delenv(PREFIX+'_DIR')
    with monkeypatch.context() as p:
        # Only execution-owner predicate and process observations are modeled;
        # exercise the actual scheduling loop and new hooks, not a copy.
        p.setattr(pool.sys.implementation,'name','pcc')
        cmd=shlex.join(vec+argv)
        if bad in ('nonzero-exit','incomplete-resource'):
            with pytest.raises((subprocess.CalledProcessError,policy.WorkerMemoryError)):
                pool.run_resource_worker_processes([cmd],[task],1,1024**3,observations=[])
        else:
            pool.run_resource_worker_processes([cmd],[task],1,1024**3,observations=[])
    if bad=='ok':
        terminal=json.loads((d/'terminal.json').read_text())
        assert terminal['pid']==42 and terminal['returncode']==0 and terminal['artifact_kind']=='ASM'
    else:
        assert not (d/'terminal.json').exists()

def test_asm_sample_restore_and_independent_zero_marker(tmp_path,monkeypatch):
    from tests.python.test_worker_cpu_pc_sampling import model,Generator
    m=sampler();p,manifest,out=sampler_fixture(tmp_path,monkeypatch)
    manifest['module_names']=[MODULE]
    monkeypatch.setenv('PCC_PROFILE_WORKER_CPU_PC_MODULE',MODULE)
    monkeypatch.setenv('PCC_PROFILE_WORKER_CPU_PC_OUTPUT_KIND','ASM')
    monkeypatch.setenv('PCC_DIRECT_INDEXED_NATIVE_OBJECT','0')
    r=request(m,p,manifest);events=[];model(m,monkeypatch,events)
    def begin(buffer,count,period):
        assert (buffer,count,period)==(123,8192,20000000)
        events.append('start');return 0
    monkeypatch.setattr(m,'_start',begin)
    gen=Generator(events)
    assert m.generate_asm_sampled(gen,r) is gen
    [sample]=list(out.iterdir())
    header=json.loads(sample.read_text().splitlines()[0])
    assert 'asm' not in header and header['period_ns']==20000000
    assert events==['alloc','start','generate','stop','drop','read','read','read']
    m.mark_asm_zero(r)
    marker=out/(sample.name+'.asm-zero')
    assert marker.read_text()=='0\n'
    marker.write_text('old');m.mark_asm_zero(r)
    assert marker.read_text()=='old'


@pytest.mark.parametrize('bad',['','phase','period'])
def test_backend_parent_terminal_phase_bound(tmp_path,monkeypatch,bad):
    d,argv,vec,task,art,result,_=inputs(tmp_path,monkeypatch);m=owner()
    monkeypatch.setenv(PREFIX+'_PHASE','backend_call')
    state=m.prepare([task],[(argv,vec)],native=True)
    new=m.bind_start(state,0,argv,vec,'d'*64,0)
    assert 'PCC_PROFILE_WORKER_CPU_PC_PHASE=backend_call' in new
    m.note_started(state,0,42,'d'*64);completed(art,result)
    sample=art/'worker-cpu-pc-0-42.samples';lines=sample.read_text().splitlines();header=json.loads(lines[0])
    header.update(phase='frontend_generate' if bad=='phase' else 'backend_call',period_ns=20000000 if bad=='period' else 40000000)
    sample.write_text(json.dumps(header)+'\n'+'\n'.join(lines[1:])+'\n')
    m.retire(state,0,42,'d'*64)
    if bad: assert not (d/'terminal.json').exists()
    else:
        terminal=json.loads((d/'terminal.json').read_text())
        assert terminal['schema']=='pcc.worker-cpu-pc-asm-terminal.v2' and terminal['phase']=='backend_call'
