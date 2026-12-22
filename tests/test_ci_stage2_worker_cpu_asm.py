"""Original ASM ownership model plus actual owned native watchdog lifecycle."""
import importlib
import json
import os
from pathlib import Path

import pytest

from tests.test_pcc_worker_cpu_pc_launch import model_capture, _owned_observable_elf, file
from tests.test_ci_stage1_function_map import LEASE,SOURCE
from scripts import platform_process_watchdog as watchdog
from pcc.frontends.python.pipeline_frontend_workers import write_worker_manifest

ROOT=Path(__file__).resolve().parents[1]
MODULE='pcc.frontends.python.codegen.class_gen'
# Exact hosted #668 identity shapes: bundle/map3, shared/outer/live/runtime5,
# prior-stage receipt five compiler fields plus test/interpreter metadata.
FULL_SOURCE={**SOURCE,'source_file_count':1609,'source_scope':'compiler-runtime-headers-build-harness-v1'}

def source_shapes(m,files):
    stage=json.loads(files['stage_receipt_path'].read_text())
    shared=json.loads(files['shared_receipt_path'].read_text())
    manifest=json.loads(files['bundle_manifest_path'].read_text())
    stage['source']={**FULL_SOURCE,'python':{'executable':'/model/python'},'test_inputs':{},'test_versions':{}}
    shared['source']=FULL_SOURCE
    emit(files['stage_receipt_path'],stage);emit(files['shared_receipt_path'],shared)
    for path,key in ((files['stage_receipt_path'],m.bundle.STAGE),(files['shared_receipt_path'],manifest['paths']['shared_receipt'])):
        manifest['files'][key].update(sha256=file(path)['sha256'],size=path.stat().st_size)
    emit(files['bundle_manifest_path'],manifest)
    emit(files['binding_path'],m.transport.make_binding(files['image_path'],files['map_path'],
          files['stage_receipt_path'],files['shared_receipt_path'],files['bundle_manifest_path'],LEASE))


def owner():return importlib.import_module('scripts.ci_stage2_worker_cpu_asm')

def emit(path,value):path.write_text(json.dumps(value)+'\n');return path

# The fixture is a static x86-64 Linux ELF that issues Linux syscalls.
@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64",))
@pytest.mark.parametrize('timeout',[False,True])
def test_actual_native_watchdog_observes_root_without_masking_timeout(tmp_path,timeout):
    image,mapping=_owned_observable_elf(tmp_path)
    seen=[]
    kwargs=dict(cwd=tmp_path,env=dict(os.environ),log_path=tmp_path/'stage2.log',
                timeout=.1 if timeout else 10,rss_limit=512*1024**2,native=True,
                observe_stage2_launch=lambda pid,argv:seen.append((pid,argv)))
    if timeout:
        with pytest.raises(TimeoutError):watchdog.run([str(image)],**kwargs)
    else:
        assert watchdog.run([str(image)],**kwargs)['command']==[str(image)]
    assert len(seen)==1 and seen[0][0]>0 and seen[0][1]==[str(image)]

def model(tmp_path,monkeypatch):
    m=owner();files,c=model_capture(tmp_path,monkeypatch)
    source_shapes(m,files)
    image=files['image_path'];mapping=files['map_path'];binding=files['binding_path']
    image_path=json.loads(binding.read_text())['compiler_producer_path']
    capture=tmp_path/'original';capture.mkdir()
    art=capture/'artifacts';art.mkdir();ast_dir=capture/'ast';ast_dir.mkdir()
    source=ROOT/'pcc/frontends/python/codegen/class_gen.py'
    ast=ast_dir/'module_0.json';ast.write_text('{"model":true}')
    exports=capture/'exports.json';exports.write_text('{"model":true}')
    result=capture/'worker.tsv';manifest=capture/'worker.manifest'
    write_worker_manifest(str(manifest),str(result),str(art),str(exports),str(ast_dir),[str(source)],[MODULE],[0],entry_module=MODULE,sibling_inits=(),ir_scaffold_mode='on',verbose=True)
    artifact=art/'module_0.direct.s';artifact.write_text('.text\n# modeled ASM\n')
    result.write_text(f'OK\t0\t{MODULE}\t0\t0\t0\t{art}/module_0.ll\t1\t2\t3\tASM\t{artifact}\n')
    pc=next(x['start'] for x in [json.loads(l) for l in mapping.read_text().splitlines()[1:]] if x['name']=='_start')
    sample=art/'worker-cpu-pc-0-42.samples'
    h=dict(schema='pcc.worker-cpu-pc.v1',module=MODULE,index=0,pid=42,phase='frontend_generate',period_ns=20000000,capacity=8192,count=1,dropped=0,compiler_image_sha256=file(image)['sha256'],source_commit=SOURCE['commit'],source_sha256=SOURCE['source_sha256'],manifest_sha256=file(manifest)['sha256'],status='ok',phase_complete=True)
    sample.write_text(json.dumps(h)+'\n'+str(pc)+'\n')
    fallback=art/(sample.name+'.asm-zero');fallback.write_text('0\n')
    sealed=tmp_path/'sealed';sealed.mkdir()
    rows={}
    for k,p in [('manifest',manifest),('source',source),('ast',ast),('exports',exports),('result',result),('artifact',artifact),('sample',sample),('fallback',fallback)]:
        q=sealed/(k+'.dat');q.write_bytes(p.read_bytes());rows[k]={**file(p),'name':q.name}
    terminal=dict(schema='pcc.worker-cpu-pc-asm-terminal.v1',status='ok',module=MODULE,index=0,pid=42,coordinator_pid=41,attempt_token='d'*64,argv=[image_path,'--pcc-python-multi-codegen-worker',str(manifest)],returncode=0,artifact_kind='ASM',compiler_image_sha256=file(image)['sha256'],source_commit=SOURCE['commit'],source_sha256=SOURCE['source_sha256'],files=rows)
    t=emit(sealed/'terminal.json',terminal)
    stage=tmp_path/'stage2.log'
    stage.write_text(f"pcc frontend admission event=start task=7 pid=42 phase='codegen' indices=[0] modules=['{MODULE}'] module_count=1\npcc direct indexed capture module={MODULE} elapsed_ms=1 supported_records=10 fallback_records=0\npcc indexed phase totals module={MODULE} target=x86_64-unknown-linux-gnu route=indexed-assembly codegen_complete=1 clock_ok=1 frontend_generate_ns=1\npcc frontend admission event=retire task=7 pid=42 phase='codegen' indices=[0] modules=['{MODULE}'] module_count=1\n")
    resources=stage.with_suffix('.resources.jsonl');emit(resources,{'elapsed':.2,'rss':10,'processes':[[41,1,image_path],[42,2,image_path]]})
    argv=[image_path,'--backend','self','--ir-scaffold=on',str(ROOT/'pcc/__main__.py'),'-o',str(tmp_path/'pcc2')]
    stage_runtime=json.loads(files['stage_receipt_path'].read_text())['runtime']['path']
    runtime_records={suffix:{**record,'path':stage_runtime+suffix} for suffix,record in c['runtime'].items()}
    pre=dict(schema='pcc.worker-cpu-pc-asm-owner.v1',status='prepared',producer=LEASE,source=FULL_SOURCE,compiler={**file(image),'path':image_path},runtime=runtime_records,map_binding_sha256=file(binding)['sha256'],argv=argv,log_path=str(stage),capture_dir=str(sealed))
    prepath=emit(tmp_path/'owner.json',pre)
    launch=emit(tmp_path/'launch.json',dict(schema='pcc.worker-cpu-pc-asm-coordinator.v1',status='launched',owner_sha256=file(prepath)['sha256'],pid=41,argv=argv))
    outer_command=['model pytest',m.NODE]
    outer=emit(tmp_path/'outer.json',dict(schema='pcc.process_tree_sample.v1',status='TIMEOUT',returncode=-15,command=outer_command,
          cwd=str(ROOT),timeout_s=3600,environment={m.MARKER:'1','PCC_CI_STAGE1_MANIFEST_SHA256':file(files['bundle_manifest_path'])['sha256'],
          'PCC_CI_STAGE1_MANIFEST':str(ROOT/m.transport.BUNDLE_MANIFEST),'PCC_CURRENT_PCC1':image_path,
          'PCC_RUNTIME_ARCHIVE':stage_runtime,'PCC_MARKER_PARTITION':'bootstrap'}))
    outer_owner=emit(tmp_path/'outer-owner.json',dict(status='FAIL',partition='bootstrap',marker='integration',platform='linux-x86_64',timeout_s=3600,source=FULL_SOURCE,producer=LEASE,manifest_sha256=file(files['bundle_manifest_path'])['sha256'],guard_result_sha256=file(outer)['sha256']))
    return m,files,prepath,launch,t,stage,resources,outer,outer_owner

@pytest.mark.parametrize('bad',['','parent-pid','worker-pid','wrong-map','bad-source','bad-count','bad-scope','outer-source-count','wrong-artifact','changed-input','outer-running','marker-off','fake-pass','missing-retire','wrong-route','wrong-period','wrong-resources','retry','marker'])
def test_offline_original_asm_binding(tmp_path,monkeypatch,bad):
    m,files,p,l,t,log,resources,outer,outer_owner=model(tmp_path,monkeypatch)
    terminal=json.loads(t.read_text());pre=json.loads(p.read_text());launch=json.loads(l.read_text());guard=json.loads(outer.read_text());owner_receipt=json.loads(outer_owner.read_text())
    if bad=='parent-pid':terminal['coordinator_pid']=99
    elif bad=='worker-pid':terminal['pid']=99
    elif bad=='wrong-map':pre['map_binding_sha256']='0'*64
    elif bad=='bad-source':pre['source']={**FULL_SOURCE,'source_sha256':'0'*64}
    elif bad=='bad-count':pre['source']={**FULL_SOURCE,'source_file_count':1608}
    elif bad=='bad-scope':pre['source']={**FULL_SOURCE,'source_scope':'unknown'}
    elif bad=='outer-source-count':owner_receipt['source']={**FULL_SOURCE,'source_file_count':1608}
    elif bad=='wrong-artifact':terminal['artifact_kind']='PCO'
    elif bad=='changed-input':(t.parent/terminal['files']['ast']['name']).write_text('changed')
    elif bad=='outer-running':guard['status']='RUNNING'
    elif bad=='marker-off':guard['environment'][m.MARKER]='0'
    elif bad=='fake-pass':owner_receipt['status']='PASS'
    elif bad=='missing-retire':log.write_text(log.read_text().split('pcc frontend admission event=retire')[0])
    elif bad=='wrong-route':log.write_text(log.read_text().replace('indexed-assembly','indexed-object'))
    elif bad=='wrong-period':
        q=t.parent/terminal['files']['sample']['name'];lines=q.read_text().splitlines();h=json.loads(lines[0]);h['period_ns']=2000000
        q.write_text(json.dumps(h)+'\n'+'\n'.join(lines[1:])+'\n');terminal['files']['sample'].update(sha256=file(q)['sha256'],bytes=q.stat().st_size)
    elif bad=='wrong-resources':emit(resources,{'elapsed':.2,'rss':10,'processes':[[41,1,str(files['image_path'])]]})
    elif bad=='retry':log.write_text(log.read_text()+log.read_text().splitlines()[0]+'\n')
    elif bad=='marker':(t.parent/terminal['files']['fallback']['name']).write_text('1\n')
    emit(t,terminal);emit(p,pre);launch['owner_sha256']=file(p)['sha256'];emit(l,launch)
    emit(outer,guard);owner_receipt['guard_result_sha256']=file(outer)['sha256'];emit(outer_owner,owner_receipt)
    args={k:v for k,v in files.items() if k not in ('capture_path','runtime_path')}
    def check():return m.build_report(**args,owner_path=p,launch_path=l,terminal_path=t,log_path=log,resources_path=resources,outer_guard_path=outer,outer_owner_path=outer_owner)
    if bad:
        with pytest.raises((ValueError,OSError)):check()
    else:
        result=check();assert result['counts']['unique']==1 and result['artifact_kind']=='ASM' and result['outer_guard_status']=='TIMEOUT' and result['period_ns']==20000000 and result['worker_gc_recording']=={'gc':False,'detail':False} and result['source']==FULL_SOURCE

def test_workflow_marker_and_ordinary_owner_unchanged():
    text=(ROOT/'.github/workflows/pcc1-package-parity.yml').read_text()
    block=text.split('id: bootstrap_owner',1)[1].split('      - name: Verify the compiled sibling',1)[0]
    assert "PCC_BOOTSTRAP_STAGE2_WORKER_CPU_PC:" in block
    assert "[stage2-x64-worker-pc]" in block and "steps.stage1_function_map.outcome == 'success'" in block
    assert 'matrix.platform == \'linux-x86_64\'' in block and 'github.event_name == \'push\'' in block
    assert 'continue-on-error:' not in block
    validate=block.split('id: stage2_worker_cpu_pc',1)[1].split('      - name:',1)[0]
    upload=block.split('      - name: Preserve optional original Stage2 ASM worker CPU PCs',1)[1]
    assert "needs.validation-plan.outputs.legacy == 'true'" in validate and "needs.validation-plan.outputs.legacy == 'true'" in upload
    assert '--optional-ci' in validate
    assert "steps.stage2_worker_cpu_pc.outcome == 'success'" in upload
    assert "steps.stage2_worker_cpu_pc.outputs.ready == 'true'" in upload
    assert 'if-no-files-found: error' in upload and 'build/stage2-worker-pc-export' in upload

def test_transport_relocates_exact_selected_files_without_reclassification(tmp_path,monkeypatch):
    m,files,p,l,t,log,resources,outer,outer_owner=model(tmp_path,monkeypatch)
    args={k:v for k,v in files.items() if k not in ('capture_path','runtime_path')}
    result=m.build_report(**args,owner_path=p,launch_path=l,terminal_path=t,log_path=log,resources_path=resources,outer_guard_path=outer,outer_owner_path=outer_owner)
    destination=tmp_path/'qualified'; work=tmp_path/'work';work.mkdir()
    # Exercise the ready=true wrapper on the fully validated modeled transport;
    # main's source-bound worker inputs are modeled here, never a hosted result.
    (work/'selected').mkdir()
    (work/'selected/terminal.json').write_bytes(t.read_bytes())
    output=tmp_path/'github-output'; output.touch()
    monkeypatch.setattr(m,'WORK',work)
    monkeypatch.setattr(m,'EXPORT',destination)
    monkeypatch.setenv('GITHUB_OUTPUT',str(output))
    def validated_transport():
        m._publish_transport(work,destination,LEASE,result,json.loads(t.read_text()),p,l,t,log,resources,outer,outer_owner)
        return 0
    monkeypatch.setattr(m,'main',validated_transport)
    assert m.optional_ci()==0 and output.read_text()=='ready=true\n'
    manifest=json.loads((destination/'manifest.json').read_text())
    assert manifest['status']=='ok' and manifest['outer_guard_status']=='TIMEOUT'
    for row in manifest['files']:
        assert file(destination/row['name'])['sha256']==row['sha256']
    relocated=m.build_report(**args,owner_path=destination/'owner.json',launch_path=destination/'launch.json',
        terminal_path=destination/'selected/terminal.json',log_path=destination/'stage2.log',
        resources_path=destination/'stage2.resources.jsonl',outer_guard_path=destination/'outer-guard.json',outer_owner_path=destination/'outer-owner.json')
    assert relocated==result
    with pytest.raises((ValueError,OSError)):
        m._publish_transport(work,destination,LEASE,result,json.loads(t.read_text()),p,l,t,log,resources,outer,outer_owner)
    assert json.loads((destination/'report.json').read_text())==result

def test_stage_environment_strips_sampling_identity_from_ordinary_stages(monkeypatch):
    from scripts import bootstrap_platform
    monkeypatch.setenv('PCC_BOOTSTRAP_STAGE2_WORKER_CPU_PC','1')
    monkeypatch.setenv('PCC_STAGE2_WORKER_CPU_ASM_DIR','/model')
    monkeypatch.setenv('PCC_STAGE2_WORKER_CPU_ASM_IMAGE_SHA256','a'*64)
    env=bootstrap_platform._stage_environment('0')
    assert not any(k.startswith('PCC_STAGE2_WORKER_CPU_ASM_') for k in env)
    assert 'PCC_BOOTSTRAP_STAGE2_WORKER_CPU_PC' not in env

# prepare() admits only a linux-x86_64 host and this test executes the ELF.
@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64",))
def test_prelaunch_model_publishes_actual_popen_before_native_error(tmp_path,monkeypatch):
    """Model lease/source receipts, actual owned exit-42 ELF and watchdog."""
    import subprocess
    m=owner();files,c=model_capture(tmp_path,monkeypatch)
    source_shapes(m,files)
    image=files['image_path'];runtime=files['runtime_path']
    binding=json.loads(files['binding_path'].read_text())
    binding['compiler_producer_path']=str(image)
    stage=json.loads(files['stage_receipt_path'].read_text());stage['runtime']['path']=str(runtime)
    emit(files['stage_receipt_path'],stage)
    args={k:v for k,v in files.items() if k not in ('capture_path','runtime_path')}
    # Only the preflight Stage1 identity is modeled; the existing actual
    # transport/map validator is exercised independently above.
    monkeypatch.setattr(m,'_paths',lambda:args)
    monkeypatch.setattr(m.transport,'validate_transport',lambda **kw:binding)
    monkeypatch.setattr(m,'ROOT',tmp_path)
    monkeypatch.setattr(m,'WORK',tmp_path/'work')
    log=tmp_path/'build/platform-bootstrap/gc0/stage2.log';log.parent.mkdir(parents=True)
    command=[str(image),'--backend','self','--ir-scaffold=on',str(tmp_path/m.ENTRY),'-o',str(log.parent/'pcc2')]
    from scripts import bootstrap_platform
    monkeypatch.setattr(bootstrap_platform,'source_identity',lambda:FULL_SOURCE)
    monkeypatch.setattr(m.launch.platform_verifier,'verify_runtime_archive',lambda *a,**k:{'source_identity':FULL_SOURCE})
    sample_env,observer=m.prepare(command,FULL_SOURCE,runtime,log)
    assert sample_env[m.PREFIX+'_DIR']==str(m.WORK/'selected')
    assert not (m.WORK/'launch.json').exists()
    with pytest.raises(subprocess.CalledProcessError) as caught:
        watchdog.run(command,cwd=tmp_path,env={**os.environ,**sample_env},log_path=log,timeout=10,rss_limit=512*1024**2,native=True,observe_stage2_launch=observer)
    assert caught.value.returncode==42
    prepared=json.loads((m.WORK/'owner.json').read_text());launched=json.loads((m.WORK/'launch.json').read_text())
    assert prepared['status']=='prepared' and launched['status']=='launched'
    assert launched['argv']==command and launched['pid']>0 and launched['owner_sha256']==file(m.WORK/'owner.json')['sha256']
    assert not (m.WORK/'selected/terminal.json').exists()

def test_asm_period_distinct_from_pco_and_actual_gc_flags(tmp_path,monkeypatch):
    m,files,p,l,t,log,resources,outer,outer_owner=model(tmp_path,monkeypatch)
    tdata=json.loads(t.read_text());sample=(t.parent/tdata['files']['sample']['name']).read_bytes()
    binding=json.loads(files['binding_path'].read_text());header=json.loads(sample.splitlines()[0])
    request={'module':MODULE,'index':0,'pid':42,'manifest':tdata['files']['manifest'],'sample':{'count':header['count'],'dropped':header['dropped']}}
    with pytest.raises(ValueError):m.report._samples(sample,request,binding)
    pcs,dropped=m.report._samples(sample,request,binding,asm=True)
    assert len(pcs)==1 and dropped==0
    guard=json.loads(outer.read_text());guard['environment'].update(PCC_PROFILE_WORKER_GC='1',PCC_PROFILE_WORKER_GC_DETAIL='1');emit(outer,guard)
    receipt=json.loads(outer_owner.read_text());receipt['guard_result_sha256']=file(outer)['sha256'];emit(outer_owner,receipt)
    args={k:v for k,v in files.items() if k not in ('capture_path','runtime_path')}
    result=m.build_report(**args,owner_path=p,launch_path=l,terminal_path=t,log_path=log,resources_path=resources,outer_guard_path=outer,outer_owner_path=outer_owner)
    assert result['worker_gc_recording']=={'gc':True,'detail':True}

def test_asm_full_buffer_reports_dropped_prefix_not_full_phase(tmp_path,monkeypatch):
    m,files,p,l,t,log,resources,outer,outer_owner=model(tmp_path,monkeypatch)
    terminal=json.loads(t.read_text());q=t.parent/terminal['files']['sample']['name']
    lines=q.read_text().splitlines();header=json.loads(lines[0]);header.update(count=8192,dropped=11)
    q.write_text(json.dumps(header)+'\n'+(lines[1]+'\n')*8192)
    terminal['files']['sample'].update(sha256=file(q)['sha256'],bytes=q.stat().st_size);emit(t,terminal)
    args={k:v for k,v in files.items() if k not in ('capture_path','runtime_path')}
    result=m.build_report(**args,owner_path=p,launch_path=l,terminal_path=t,log_path=log,
                          resources_path=resources,outer_guard_path=outer,outer_owner_path=outer_owner)
    assert result['capture_censored'] is True and result['counts']['stored']==8192 and result['counts']['dropped']==11
    assert result['counts']['unique']==8192 and 'prefix' in result['scope']

def test_asm_gc_detail_without_gc_refuses(tmp_path,monkeypatch):
    m,files,p,l,t,log,resources,outer,outer_owner=model(tmp_path,monkeypatch)
    guard=json.loads(outer.read_text());guard['environment'].update(PCC_PROFILE_WORKER_GC='0',PCC_PROFILE_WORKER_GC_DETAIL='1');emit(outer,guard)
    receipt=json.loads(outer_owner.read_text());receipt['guard_result_sha256']=file(outer)['sha256'];emit(outer_owner,receipt)
    args={k:v for k,v in files.items() if k not in ('capture_path','runtime_path')}
    with pytest.raises(ValueError):
        m.build_report(**args,owner_path=p,launch_path=l,terminal_path=t,log_path=log,
                       resources_path=resources,outer_guard_path=outer,outer_owner_path=outer_owner)


def test_optional_ci_only_absent_terminal_is_unavailable(tmp_path, monkeypatch):
    m=owner()
    work=tmp_path/'work'; work.mkdir()
    export=tmp_path/'export'
    output=tmp_path/'github-output'; output.touch()
    monkeypatch.setattr(m,'WORK',work)
    monkeypatch.setattr(m,'EXPORT',export)
    monkeypatch.setenv('GITHUB_OUTPUT',str(output))
    monkeypatch.setattr(m,'main',lambda:pytest.fail('missing terminal reached strict admission'))
    assert m.optional_ci()==0 and output.read_text()=='ready=false\n'
    assert not export.exists()
    (work/'selected').mkdir()
    (work/'selected/terminal.json').write_text('{}')
    output.write_text('')
    for error in (ValueError('invalid evidence'), RuntimeError('unexpected failure'), FileNotFoundError('required bound input missing')):
        def reject():
            raise error
        monkeypatch.setattr(m,'main',reject)
        with pytest.raises(type(error),match=str(error)):
            m.optional_ci()
        assert output.read_text()=='' and not export.exists()
    monkeypatch.setattr(m,'main',lambda:0)
    with pytest.raises(ValueError,match='export is missing'):
        m.optional_ci()
    assert output.read_text()==''
    export.mkdir()
    with pytest.raises(ValueError,match='prior ASM diagnostic export'):
        m.optional_ci()
    assert output.read_text()==''

def test_prepare_refusal_is_bounded_durable_and_no_secret(tmp_path,monkeypatch,capsys):
    m=owner()
    from scripts import bootstrap_platform
    monkeypatch.setattr(m,'ROOT',tmp_path)
    monkeypatch.setattr(m,'WORK',tmp_path/'missing-work')
    monkeypatch.setattr(m,'EXPORT',tmp_path/'missing-export')
    monkeypatch.setattr(m.bundle,'workflow_lease',lambda:LEASE)
    monkeypatch.setattr(bootstrap_platform,'source_identity',lambda:FULL_SOURCE)
    out=tmp_path/'build/platform-bootstrap/gc0';out.mkdir(parents=True)
    command=[str(tmp_path/m.bundle.layout('linux-x86_64')[0]['compiler']),'--backend','self','--ir-scaffold=on',str(tmp_path/m.ENTRY),'-o',str(out/'pcc2')]
    # Unexpected arbitrary exception text must not leak into compact CI.
    error=ValueError('secret-example-'+('x'*4096))
    bootstrap_platform._record_stage2_prepare_refusal(out,FULL_SOURCE,command,error)
    path=out/'stage2-worker-pc-prepare/receipt.json'
    data=path.read_bytes();receipt=json.loads(data)
    assert len(data)<4096 and b'secret-example' not in data
    assert receipt['status']=='unavailable' and receipt['source']==FULL_SOURCE and receipt['argv']==command
    bootstrap_platform._record_stage2_prepare_refusal(out,FULL_SOURCE,command,RuntimeError('different'))
    assert path.read_bytes()==data
    output=tmp_path/'github-output';output.touch();monkeypatch.setenv('GITHUB_OUTPUT',str(output))
    assert m.optional_ci()==0 and output.read_text()=='ready=false\n'
    assert 'prepare' in capsys.readouterr().out.lower()
    assert not m.EXPORT.exists()

@pytest.mark.parametrize('bad',['stage-count','stage-scope','shared-count','shared-scope','owner-reduced','owner-extra','map-extra','bool-count'])
def test_full_source_admission_preserves_all_real_fields(tmp_path,monkeypatch,bad):
    m,files,*_=model(tmp_path,monkeypatch)
    binding=json.loads(files['binding_path'].read_text());stage=json.loads(files['stage_receipt_path'].read_text());shared=json.loads(files['shared_receipt_path'].read_text())
    full=dict(FULL_SOURCE)
    assert full!=binding['source'] and m._source_bound(full,binding,stage,shared)==full
    if bad=='stage-count':stage['source']['source_file_count']-=1
    elif bad=='stage-scope':stage['source']['source_scope']='foreign'
    elif bad=='shared-count':shared['source']['source_file_count']-=1
    elif bad=='shared-scope':shared['source']['source_scope']='foreign'
    elif bad=='owner-reduced':full=dict(SOURCE)
    elif bad=='owner-extra':full['extra']='foreign'
    elif bad=='map-extra':binding['source']['source_file_count']=1609
    else:full['source_file_count']=True
    with pytest.raises(ValueError):m._source_bound(full,binding,stage,shared)

def test_real_stage_owner_prepare_refusal_does_not_replace_compile_error(tmp_path,monkeypatch):
    from scripts import bootstrap_platform as platform
    from tests.python.test_platform_bootstrap_shared import _fake_platform
    m=owner()
    events=_fake_platform(tmp_path,monkeypatch)
    # Baseline shared Stage1 and normal Stage2 chain are exact modeled owner
    # calls; only the actual optional preparation throws. No real pcc1 claim.
    shared=platform.run_chain('0',tmp_path/'shared',stage_limit=1,lock_held=True)
    monkeypatch.setenv(m.MARKER,'1')
    monkeypatch.setattr(m.bundle,'workflow_lease',lambda:LEASE)
    attempts=[]
    def refused(command,source,runtime,log):
        attempts.append((command,source,log))
        raise m.PrepareRefusal('source-identity','ValueError')
    monkeypatch.setattr(m,'prepare',refused)
    original=platform.run
    failure=RuntimeError('ordinary compiler error')
    def guard(command,**options):
        if Path(options['log_path']).name=='stage2.log':
            assert 'observe_stage2_launch' not in options
            assert not any(k.startswith(m.PREFIX+'_') for k in options['env'])
            raise failure
        return original(command,**options)
    monkeypatch.setattr(platform,'run',guard)
    out=tmp_path/'gc0'
    with pytest.raises(RuntimeError) as caught:
        platform.run_chain('0',out,stage_limit=2,shared=shared,lock_held=True)
    assert caught.value is failure and len(attempts)==1
    refusal=json.loads((out/'stage2-worker-pc-prepare/receipt.json').read_text())
    assert refusal['phase']=='source-identity' and refusal['error_type']=='ValueError'
    assert refusal['argv']==attempts[0][0] and refusal['source']==attempts[0][1]
    assert json.loads((out/'failure.json').read_text())['error']==str(failure)


@pytest.mark.parametrize('bad',['','marker','owner','terminal','sample','period'])
def test_backend_report_independent_phase_owner(tmp_path,monkeypatch,bad):
    m,files,p,l,t,log,resources,outer,outer_owner=model(tmp_path,monkeypatch)
    pre=json.loads(p.read_text());terminal=json.loads(t.read_text());launcher=json.loads(l.read_text())
    guard=json.loads(outer.read_text());owner_receipt=json.loads(outer_owner.read_text())
    pre.update(schema='pcc.worker-cpu-pc-asm-owner.v2',phase='frontend_generate' if bad=='owner' else 'backend_call')
    terminal.update(schema='pcc.worker-cpu-pc-asm-terminal.v2',phase='frontend_generate' if bad=='terminal' else 'backend_call')
    sample=t.parent/terminal['files']['sample']['name'];lines=sample.read_text().splitlines();header=json.loads(lines[0])
    header.update(phase='frontend_generate' if bad=='sample' else 'backend_call',period_ns=20000000 if bad=='period' else 40000000)
    sample.write_text(json.dumps(header)+'\n'+'\n'.join(lines[1:])+'\n')
    terminal['files']['sample'].update(sha256=file(sample)['sha256'],bytes=sample.stat().st_size)
    guard['environment'][m.MARKER]='1' if bad=='marker' else 'backend'
    emit(p,pre);launcher['owner_sha256']=file(p)['sha256'];emit(l,launcher);emit(t,terminal)
    emit(outer,guard);owner_receipt['guard_result_sha256']=file(outer)['sha256'];emit(outer_owner,owner_receipt)
    args={k:v for k,v in files.items() if k not in ('capture_path','runtime_path')}
    def check():return m.build_report(**args,owner_path=p,launch_path=l,terminal_path=t,log_path=log,resources_path=resources,outer_guard_path=outer,outer_owner_path=outer_owner)
    if bad:
        with pytest.raises(ValueError):check()
    else:
        result=check()
        assert result['schema']=='pcc.worker-cpu-pc-asm-report.v2' and result['phase']=='backend_call' and result['period_ns']==40000000
        assert result['outer_guard_status']=='TIMEOUT' and result['outer_owner_status']=='FAIL'


def test_backend_marker_exclusive_and_map_required():
    text=(ROOT/'.github/workflows/pcc1-package-parity.yml').read_text()
    block=text.split('id: bootstrap_owner',1)[1].split('      - name: Verify the compiled sibling',1)[0]
    env=next(line for line in block.splitlines() if 'PCC_BOOTSTRAP_STAGE2_WORKER_CPU_PC:' in line)
    assert "[stage2-x64-worker-pc-backend]" in env and "'backend'" in env
    assert "!contains(github.event.head_commit.message, '[stage2-x64-worker-pc]')" in env
    assert "!contains(github.event.head_commit.message, '[stage2-x64-worker-pc-backend]')" in env
    assert "steps.stage1_function_map.outcome == 'success'" in env
