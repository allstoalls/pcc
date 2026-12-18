"""Model capture/PC protocol with real owned ELF/map/PCO and real guard child."""
import hashlib
import importlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

import pytest

from pcc.backend import elf_x86_64 as elf, owned_elf_link
from pcc.backend.x86_64_asm_driver import assemble_file
from pcc.frontends.python.pipeline_frontend_workers import write_worker_manifest
from scripts import ci_stage1_function_map as transport, ci_stage1_bundle as bundle
from tests.test_ci_stage1_function_map import _receipt_fixture, _json, LEASE, SOURCE
from tests.python.test_elf_x86_64 import _exit_42_object

ROOT = Path(__file__).resolve().parents[1]
MODULE = 'pcc.frontends.c.passes.context'
TARGET = 'x86_64-unknown-linux-gnu'


def owner(): return importlib.import_module('scripts.pcc_worker_cpu_pc_launch')


def file(path):
    return {'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'bytes':path.stat().st_size}


def model_capture(tmp_path, monkeypatch):
    # Successful hosted source receipts are MODELED in this unit; never
    # interpret the owned exit-42 ELF as an actual pcc1 compiler.
    image,mapping,stage,shared,manifest_bundle=_receipt_fixture(tmp_path)
    runtime=tmp_path/'libpy_runtime_pcc_py.a'
    triplet={}
    for suffix in ('','.provenance.json','.capi_syms'):
        p=Path(str(runtime)+suffix);p.write_bytes(('model runtime'+suffix).encode());triplet[suffix]=file(p)
    sr=json.loads(stage.read_text());sh=json.loads(shared.read_text());br=json.loads(manifest_bundle.read_text())
    for suffix,key in (('','sha256'),('.provenance.json','provenance_sha256'),('.capi_syms','capi_inventory_sha256')):
        digest=triplet[suffix]['sha256'];sr['runtime']['hashes'][suffix]=digest;sh['runtime'][key]=digest
        br['files'][bundle.RUNTIME+suffix]['sha256']=digest;br['files'][bundle.RUNTIME+suffix]['size']=triplet[suffix]['bytes']
    _json(stage,sr);_json(shared,sh);br['files'][bundle.STAGE].update(sha256=file(stage)['sha256'],size=stage.stat().st_size)
    br['files'][br['paths']['shared_receipt']].update(sha256=file(shared)['sha256'],size=shared.stat().st_size);_json(manifest_bundle,br)
    binding=_json(tmp_path/'binding.json',transport.make_binding(image,mapping,stage,shared,manifest_bundle,LEASE))
    capture=tmp_path/'capture';capture.mkdir();ast_dir=capture/'ast';ast_dir.mkdir();artifacts=capture/'artifacts';artifacts.mkdir()
    source=ROOT/'pcc/frontends/c/passes/context.py'; ast=_json(ast_dir/'module_0.json',{'fixture':'modeled AST'})
    exports=_json(capture/'exports.json',{'fixture':'modeled exports'})
    manifest=capture/'worker.manifest'; result=capture/'result.tsv'
    write_worker_manifest(str(manifest),str(result),str(artifacts),str(exports),str(ast_dir),[str(source)],[MODULE],[0],entry_module=MODULE,sibling_inits=(),ir_scaffold_mode='on',verbose=True)
    plan=capture/'plan'; destination=capture/'pcc2'; plan.write_text('\n'.join(['pcc.frontend-codegen-plan.v2',str(image),str(destination),str(runtime),str(plan)+'.link-profile.json',str(plan)+'.internal-inputs',str(artifacts),'1','0','1','1','pidx-pco-v1',str(manifest)])+'\n')
    argv=[str(image),'--backend','self','--ir-scaffold=on',str(source),'-o',str(destination)]
    guard=_json(capture/'guard.json',{'schema':'pcc.process_tree_sample.v1','status':'COMPLETE','returncode':0,'command':argv,
         'environment':{'PCC_DEFER_FRONTEND_CODEGEN_PLAN':str(plan),'PCC_DEFER_FRONTEND_OUTPUT':str(destination),'PCC_RUNTIME_ARCHIVE':str(runtime)}})
    receipt={'schema':'pcc.worker-cpu-pc-capture.v1','status':'ok','producer':LEASE,'source':SOURCE,
             'compiler':{**file(image),'post_sha256':file(image)['sha256']},'runtime':triplet,'argv':argv,'guard':file(guard),
             'plan':file(plan),'manifest':file(manifest),'inputs':{'ast':file(ast),'exports':file(exports),'source':file(source)},'module':MODULE,'index':0}
    receipt_path=_json(capture/'receipt.json',receipt)
    m=owner();monkeypatch.setattr(m.bootstrap_platform,'source_identity',lambda:SOURCE)
    monkeypatch.setattr(m.platform_verifier,'verify_runtime_archive',lambda *a,**k:{'source_identity':SOURCE})
    return dict(image_path=image,map_path=mapping,binding_path=binding,stage_receipt_path=stage,shared_receipt_path=shared,bundle_manifest_path=manifest_bundle,
                lease=LEASE,capture_path=receipt_path,runtime_path=runtime),receipt


def test_model_capture_and_rewrite_exact_input_tail(tmp_path,monkeypatch):
    files,receipt=model_capture(tmp_path,monkeypatch);m=owner();admitted=m.admit_capture(**files)
    assert admitted['capture']==receipt
    new=tmp_path/'arm';new.mkdir();(new/'artifacts').mkdir()
    manifest=m.rewrite_manifest(admitted,new)
    before=Path(receipt['manifest']['path']).read_bytes().splitlines(keepends=True)
    after=manifest.read_bytes().splitlines(keepends=True)
    assert after[:1]==before[:1] and after[3:]==before[3:]
    assert after[1:3]==[os.fsencode(new/'worker.tsv')+b'\n',os.fsencode(new/'artifacts')+b'\n']


@pytest.mark.parametrize('bad',['status','lease','source','post-image','manifest','ast','exports','runtime','guard','plan','selected-index','wrong-source-path','capture-symlink'])
def test_capture_mismatch_refuses_before_launch(tmp_path,monkeypatch,bad):
    files,r=model_capture(tmp_path,monkeypatch)
    if bad=='status':r['status']='FAIL'
    elif bad=='lease':r['producer']={**LEASE,'run_attempt':5}
    elif bad=='source':r['source']={**SOURCE,'source_sha256':'0'*64}
    elif bad=='post-image':r['compiler']['post_sha256']='0'*64
    elif bad in ('manifest','ast','exports','runtime'):
        q=Path(r['manifest']['path'] if bad=='manifest' else r['runtime']['']['path'] if bad=='runtime' else r['inputs'][bad]['path'])
        with q.open('ab') as s:s.write(b'x')
    elif bad=='guard':
        p=Path(r['guard']['path']);j=json.loads(p.read_text());j['status']='TIMEOUT';_json(p,j);r['guard']=file(p)
    elif bad=='plan':
        p=Path(r['plan']['path']);data=p.read_text().splitlines();data[-1]+='x';p.write_text('\n'.join(data)+'\n');r['plan']=file(p)
    elif bad=='selected-index':r['index']=1
    elif bad=='wrong-source-path':r['inputs']['source']['path']+= 'x'
    else:
        p=files['capture_path'];q=p.with_name('other.json');p.rename(q);p.symlink_to(q)
        with pytest.raises((ValueError,OSError)):owner().admit_capture(**files)
        return
    _json(files['capture_path'],r)
    with pytest.raises((ValueError,OSError)):owner().admit_capture(**files)


def test_fixed_environment_does_not_inherit_profile_or_pidx(tmp_path,monkeypatch):
    files,r=model_capture(tmp_path,monkeypatch);m=owner();a=m.admit_capture(**files)
    monkeypatch.setenv('PCC_PROFILE_WORKER_CPU_PC','1');monkeypatch.setenv('PCC_INDEXED_HANDOFF_REQUEST','foreign')
    monkeypatch.setenv('PCC_DIRECT_INDEXED_SIDECAR','1');monkeypatch.setenv('PCC_PROFILE_WORKER_GC','1')
    d=tmp_path/'arm';d.mkdir();(d/'artifacts').mkdir();manifest=m.rewrite_manifest(a,d)
    off=m.arm_environment(a,d,manifest,mode='native-off'); on=m.arm_environment(a,d,manifest,mode='native-on')
    assert off['PCC_DIRECT_INDEXED_SIDECAR']==on['PCC_DIRECT_INDEXED_SIDECAR']=='0'
    assert off['PCC_PROFILE_WORKER_GC']==on['PCC_PROFILE_WORKER_GC']=='0'
    assert not off.get('PCC_INDEXED_HANDOFF_REQUEST') and 'PCC_PROFILE_WORKER_CPU_PC' not in off
    assert on['PCC_PROFILE_WORKER_CPU_PC']=='1' and on['PCC_PROFILE_WORKER_CPU_PC_MANIFEST_SHA256']==file(manifest)['sha256']


def _owned_observable_elf(tmp_path):
    # Actual owned static ELF allocates/touches bounded ordinary pages, then
    # sleeps briefly so the real guard observes it rather than the wrapper.
    asm=''' .intel_syntax noprefix
.text
.globl _start
.type _start,@function
_start:
 mov rax, 9
 xor rdi, rdi
 mov rsi, 33554432
 mov rdx, 3
 mov r10, 34
 mov r8, -1
 xor r9, r9
 syscall
 mov rdi, rax
 mov rcx, 8192
.Ltouch:
 mov byte ptr [rdi], 1
 add rdi, 4096
 sub rcx, 1
 jne .Ltouch
 sub rsp, 16
 mov qword ptr [rsp], 0
 mov qword ptr [rsp + 8], 500000000
 mov rax, 35
 mov rdi, rsp
 xor rsi, rsi
 syscall
 mov rax, 60
 xor rdi, rdi
 syscall
.size _start, .-_start
'''
    artifact=tmp_path/'fixture.pco';artifact.write_bytes(elf.emit_relocatable(assemble_file(asm)))
    image=tmp_path/'fixture';mapping=tmp_path/'fixture.functions.jsonl'
    owned_elf_link.link_inputs(target=TARGET,output=str(image),objects=[str(artifact)],function_map_path=str(mapping))
    return image,mapping


def _campaign_cpu():
    # The modeled campaign never pins a CPU; it only carries the number.
    return min(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else 0


@pytest.mark.pcc_gate(probe=lambda: platform.system() == 'Linux' and platform.machine() == 'x86_64')
def test_real_guard_and_wait4_child_owner_not_modeled(tmp_path):
    m=owner();image,mapping=_owned_observable_elf(tmp_path);transport.validate_function_map(image,mapping)
    manifest=tmp_path/'worker.manifest';manifest.write_text('model manifest only\n')
    argv=[str(image),'--pcc-python-multi-codegen-worker',str(manifest)]
    record=m.run_owned_guard(tmp_path,argv,dict(os.environ),cpu=min(os.sched_getaffinity(0)),timeout=10,rss_limit=536870912,reserve=2147483648,hold_lock=False)
    assert record['child']['returncode']==0 and record['child']['pid']>0
    assert record['child']['argv']==argv and record['child']['cpu_user_s']>=0
    guard=json.loads(Path(record['guard']['path']).read_text())
    assert guard['largest_process_observed']['pid']==record['child']['pid']
    assert guard['largest_process_observed']['command']==' '.join(argv)


@pytest.mark.parametrize('bad',['','pcodiff','off-sample','foreign-pid','partial','changed-input','worker-fail'])
def test_campaign_exact_three_arm_pco_and_consumer_model(tmp_path,monkeypatch,bad):
    """Model protocol producer, actual source/manifest/PCO/map bytes and consumer.

    The separate real guard test establishes actual child PID/argv observation;
    this modeled native worker is not pcc1 and its PCs are not CPU samples.
    """
    import contextlib
    files,capture=model_capture(tmp_path,monkeypatch);m=owner()
    monkeypatch.setattr(m.compile_ab,'_performance_lock',lambda:contextlib.nullcontext())
    rows=[json.loads(x) for x in files['map_path'].read_text().splitlines()[1:]]
    pc=next(x['start'] for x in rows if x['name']=='_start')
    seen=[]
    def worker(directory,argv,environment,**kwargs):
        mode=directory.name;seen.append(mode);pid=123+len(seen)
        manifest=Path(argv[-1]);paths=m.report._manifest(manifest.read_bytes(),0,MODULE)
        result=Path(paths['result']);artifact=Path(paths['artifact']);obj=elf.emit_relocatable(_exit_42_object())
        artifact.write_bytes(obj+(b'x' if bad=='pcodiff' and mode=='native-on' else b''))
        result.write_text(f'OK\t0\t{MODULE}\t0\t0\t0\t{paths["ir"]}\t1\t2\t3\tPCO\t{artifact}\n')
        if bad=='worker-fail' and mode=='native-off':raise ValueError('modeled real guard failure')
        if mode=='native-on' or (bad=='off-sample' and mode=='native-off'):
            h={'schema':'pcc.worker-cpu-pc.v1','module':MODULE,'index':0,'pid':pid,'phase':'frontend_generate','period_ns':2000000,
               'capacity':8192,'count':1,'dropped':0,'compiler_image_sha256':file(files['image_path'])['sha256'],
               'source_commit':SOURCE['commit'],'source_sha256':SOURCE['source_sha256'],'manifest_sha256':file(manifest)['sha256'],
               'status':'ok','phase_complete':True}
            sample=Path(paths['ir_dir'])/f'worker-cpu-pc-0-{pid if bad!="foreign-pid" else pid+1}.samples'
            if bad=='partial':sample=sample.with_name(sample.name+'.partial')
            sample.write_text(json.dumps(h)+'\n'+str(pc)+'\n')
        if bad=='changed-input' and mode=='native-off':
            with Path(capture['inputs']['ast']['path']).open('ab') as f:f.write(b'bad')
        guard=_json(directory/'guard.json',{'schema':'pcc.process_tree_sample.v1','status':'COMPLETE','returncode':0,'command':argv,
            'largest_process_observed':{'pid':pid,'command':' '.join(argv),'manifest_paths':[str(manifest)]}})
        child={'schema':m.CHILD_SCHEMA,'pid':pid,'argv':argv,'returncode':0,'maxrss_kib':1,'wall_s':1.0,'cpu_user_s':.5,'cpu_system_s':.1}
        childpath=_json(directory/'child.json',child)
        return {'child':child,'guard':file(guard),'child_receipt':file(childpath)}
    monkeypatch.setattr(m,'run_owned_guard',worker)
    output=tmp_path/'campaign'
    if bad:
        with pytest.raises((ValueError,OSError)):m.run_campaign(**files,output_dir=output,cpu=_campaign_cpu())
        assert not (output/'launch.json').exists()
    else:
        summary=m.run_campaign(**files,output_dir=output,cpu=_campaign_cpu())
        assert seen==['host-off','native-off','native-on'] and summary['status']=='ok'
        actual=json.loads((output/'report.json').read_text());assert actual['counts']['unique']==1
        assert (output/'launch.json').exists() and not (output/'launch.json.partial').exists()
