#!/usr/bin/env python3
"""Admit original Stage2 class_gen ASM sampling; never compile or replay.

The optional actual watchdog launch receipt survives outer CI timeout. Only
the independently observed successful selected scheduler worker may qualify.
Its enclosing bootstrap result remains a separate ordinary gate.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import sys

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from scripts import ci_stage1_bundle as bundle
from scripts import ci_stage1_function_map as transport
from scripts import pcc_worker_cpu_pc_report as report
from scripts import pcc_worker_cpu_pc_launch as launch
from scripts.ci_bootstrap_partition import INTEGRATION_SECONDS

MODULE='pcc.frontends.python.codegen.class_gen'
ENTRY='pcc/__main__.py'
NODE='tests/python/gc/test_pcc_bootstrap_full_gc0.py::test_full_three_stage_bootstrap_self_gc0'
PREFIX='PCC_STAGE2_WORKER_CPU_ASM'
MARKER='PCC_BOOTSTRAP_STAGE2_WORKER_CPU_PC'
WORK=ROOT/'build/stage2-worker-pc-original'
EXPORT=ROOT/'build/stage2-worker-pc-export'
LIMIT=128*1024*1024
LOG_LIMIT=32*1024*1024
OWNER_SCHEMA='pcc.worker-cpu-pc-asm-owner.v1'
COORDINATOR_SCHEMA='pcc.worker-cpu-pc-asm-coordinator.v1'
TERMINAL_SCHEMA='pcc.worker-cpu-pc-asm-terminal.v1'
REPORT_SCHEMA='pcc.worker-cpu-pc-asm-report.v1'
BACKEND_OWNER_SCHEMA='pcc.worker-cpu-pc-asm-owner.v2'
BACKEND_TERMINAL_SCHEMA='pcc.worker-cpu-pc-asm-terminal.v2'
BACKEND_REPORT_SCHEMA='pcc.worker-cpu-pc-asm-report.v2'
_RUNTIME=('', '.provenance.json', '.capi_syms')
_require=report._require


def _paths():
    paths,_=bundle.layout('linux-x86_64')
    return dict(image_path=ROOT/paths['compiler'],map_path=ROOT/transport.OUTPUT_DIR/'function-map.jsonl',
                binding_path=ROOT/transport.OUTPUT_DIR/'receipt.json',stage_receipt_path=ROOT/paths['stage_receipt'],
                shared_receipt_path=ROOT/paths['shared_receipt'],bundle_manifest_path=ROOT/transport.BUNDLE_MANIFEST,
                lease=bundle.workflow_lease())


def _record(path,limit=bundle.MAX_FILE):
    return launch._identity(path,limit)


def _read(path,limit=transport.MAX_RECEIPT_BYTES):
    row=_record(path,limit)
    return transport._json(report._read_bound(path,row,limit,keep=True)),row


def _runtime_records(runtime):
    return {suffix:_record(Path(str(runtime)+suffix)) for suffix in _RUNTIME}


def _runtime_bound(records,stage):
    report._keys(records,set(_RUNTIME),'ASM runtime triplet')
    for suffix,row in records.items():
        report._record(row)
        _require(row['path']==stage['runtime']['path']+suffix and row['sha256']==stage['runtime']['hashes'][suffix],
                 'ASM runtime differs from successful Stage1 bundle')


_SOURCE_MAP_KEYS={'commit','source_sha256','clean_commit'}
_SOURCE_FULL_KEYS=_SOURCE_MAP_KEYS|{'source_file_count','source_scope'}
_SOURCE_SCOPE='compiler-runtime-headers-build-harness-v1'
_REFUSAL_SCHEMA='pcc.worker-cpu-pc-asm-prepare-refusal.v1'
_PREPARE_PHASES={'stage1-transport','source-identity','compiler-image','runtime-triplet','stage2-command',
                 'runtime-strict-admission','owner-publication','prepare-import'}
_ERROR_TYPES={'ValueError','TypeError','KeyError','RuntimeError','OSError','FileNotFoundError','FileExistsError',
              'PermissionError','ImportError','ModuleNotFoundError','CalledProcessError','Exception'}


def _full_source(value, *, stage_metadata=False):
    _require(type(value) is dict and (_SOURCE_FULL_KEYS<=set(value) if stage_metadata else set(value)==_SOURCE_FULL_KEYS),
             'ASM full source identity shape differs')
    full={key:value[key] for key in _SOURCE_FULL_KEYS}
    _require(bundle.valid_digest(full['commit'],40) and bundle.valid_digest(full['source_sha256'])
             and full['clean_commit'] is True and type(full['source_file_count']) is int
             and full['source_file_count']>0 and full['source_scope']==_SOURCE_SCOPE,
             'ASM full source identity differs')
    return full


def _source_bound(source,binding,stage,shared):
    full=_full_source(source)
    reduced={key:full[key] for key in _SOURCE_MAP_KEYS}
    _require(type(binding['source']) is dict and set(binding['source'])==_SOURCE_MAP_KEYS
             and binding['source']==reduced
             and _full_source(stage['source'],stage_metadata=True)==full
             and _full_source(shared['source'])==full,'ASM source identities differ across Stage1 and original owner')
    return full


class PrepareRefusal(ValueError):
    def __init__(self,phase,cause_type):
        self.phase=phase
        self.cause_type=cause_type
        super().__init__('ASM prepare refused at '+phase+' ('+cause_type+')')


def prepare(command,source,runtime,log_path,*,phase=report.PHASE):
    """Optional prelaunch identity; called only by existing actual Stage2 owner."""
    from scripts import bootstrap_platform
    sample_phase=phase
    phase='stage1-transport'
    try:
        _require(sample_phase in (report.PHASE,report.ASM_BACKEND_PHASE),'unsupported ASM sample phase')
        args=_paths()
        binding=transport.validate_transport(**args)
        stage,_=_read(args['stage_receipt_path'])
        shared,_=_read(args['shared_receipt_path'])
        phase='source-identity'
        source=_source_bound(source,binding,stage,shared)
        _require(_full_source(bootstrap_platform.source_identity())==source,'ASM live source differs')
        phase='compiler-image'
        image=_record(args['image_path'])
        _require(bundle.host_platform()=='linux-x86_64' and image['path']==binding['compiler_producer_path']
                 and image['sha256']==binding['compiler_sha256'] and image['bytes']==binding['compiler_bytes']
                 and os.access(args['image_path'],os.X_OK),'actual Stage2 compiler differs from admitted map')
        phase='runtime-triplet'
        runtime_records=_runtime_records(runtime)
        _runtime_bound(runtime_records,stage)
        phase='stage2-command'
        _require(command==[image['path'],'--backend','self','--ir-scaffold=on',str(ROOT/ENTRY),'-o',str(log_path.parent/'pcc2')]
                 and log_path==ROOT/'build/platform-bootstrap/gc0/stage2.log','actual Stage2 command differs')
        phase='runtime-strict-admission'
        _require(_full_source(launch.platform_verifier.verify_runtime_archive(Path(runtime),source_root=ROOT,
                 threads=True,refcount='atomic')['source_identity'])==source,'actual runtime source differs')
        phase='owner-publication'
        WORK.mkdir(mode=0o700,exist_ok=False)
        capture=WORK/'selected'
        receipt=WORK/'owner.json'
        owner={'schema':OWNER_SCHEMA,'status':'prepared','producer':args['lease'],'source':source,
               'compiler':image,'runtime':runtime_records,'map_binding_sha256':_record(args['binding_path'])['sha256'],
               'argv':command,'log_path':str(log_path),'capture_dir':str(capture)}
        if sample_phase==report.ASM_BACKEND_PHASE:
            owner['schema']=BACKEND_OWNER_SCHEMA
            owner['phase']=sample_phase
        launch._write_new(receipt,owner)
        owner_record=_record(receipt)
    except Exception as exc:
        # Only fixed phase and exception classification escape this boundary;
        # never serialize arbitrary exception text or ambient environment.
        cause=type(exc).__name__
        raise PrepareRefusal(phase,cause if cause in _ERROR_TYPES else 'Exception') from exc
    def observed(pid,argv):
        _require(argv==command and type(pid) is int and pid>0,'actual coordinator launch differs')
        partial=WORK/'launch.json.partial'
        launch._write_new(partial,{'schema':COORDINATOR_SCHEMA,'status':'launched',
                          'owner_sha256':owner_record['sha256'],'pid':pid,'argv':argv})
        _require(not os.path.lexists(WORK/'launch.json'),'coordinator receipt already exists')
        os.replace(partial,WORK/'launch.json')
    env={PREFIX+'_DIR':str(capture),PREFIX+'_IMAGE':image['path'],PREFIX+'_IMAGE_SHA256':image['sha256'],
         PREFIX+'_SOURCE_COMMIT':source['commit'],PREFIX+'_SOURCE_SHA256':source['source_sha256']}
    if sample_phase==report.ASM_BACKEND_PHASE:
        env[PREFIX+'_PHASE']=sample_phase
    return env,observed


def _prepare_refusal():
    """Read the compact normal-artifact refusal only when actually present."""
    path=ROOT/'build/platform-bootstrap/gc0/stage2-worker-pc-prepare/receipt.json'
    if not os.path.lexists(path):
        return None
    from scripts import bootstrap_platform
    value,_=_read(path,4096)
    report._keys(value,{'schema','status','source','producer','argv','phase','error_type'},'ASM prepare refusal')
    paths,_=bundle.layout('linux-x86_64')
    _require(value['schema']==_REFUSAL_SCHEMA and value['status']=='unavailable'
             and _full_source(value['source'])==_full_source(bootstrap_platform.source_identity())
             and value['producer']==bundle.workflow_lease()
             and value['argv']==[str(ROOT/paths['compiler']),'--backend','self','--ir-scaffold=on',str(ROOT/ENTRY),
                                '-o',str(ROOT/'build/platform-bootstrap/gc0/pcc2')]
             and value['phase'] in _PREPARE_PHASES and value['error_type'] in _ERROR_TYPES,
             'ASM prepare refusal identity differs')
    return value


def _captured_file(directory,record,limit,*,keep=False):
    report._keys(record,report._FILE_KEYS|{'name'},'selected captured file')
    name=record['name']
    _require(type(name) is str and bool(name) and Path(name).name==name and name not in ('.','..','terminal.json','terminal.json.partial'),
             'selected capture file name differs')
    path=directory/name
    _require(path.resolve(strict=True)==path and path.is_file(),'selected capture file is aliased')
    return report._read_bound(path,{k:record[k] for k in report._FILE_KEYS},limit,keep=keep)


def _observations(log_path,resources_path,owner,terminal):
    log_record=_record(log_path,LOG_LIMIT)
    text=report._read_bound(log_path,log_record,LOG_LIMIT,keep=True).decode('utf-8')
    # The live scheduler reports task, actual native PID and singleton index.
    # Don't match a different module, failed attempt or worker from a retry.
    pattern=re.compile(r"^pcc frontend admission event=(\S+) task=(\d+) pid=(\d+) phase='codegen' indices=\[(\d+)\] modules=\['"+re.escape(MODULE)+r"'\] module_count=1(?: |$)")
    events=[]
    for line in text.splitlines():
        m=pattern.match(line)
        if m and int(m[4])==terminal['index']:
            events.append((m[1],int(m[2]),int(m[3])))
    _require(len(events)==2 and events[0][0] in ('start','calibrate') and events[1][0]=='retire'
             and events[0][1:]==events[1][1:] and events[0][2]==terminal['pid'],
             'actual original scheduler start/retire differs or retry occurred')
    capture=re.compile(r'^pcc direct indexed capture module='+re.escape(MODULE)+r' elapsed_ms=\d+ supported_records=\d+ fallback_records=0$')
    route=re.compile(r'^pcc indexed phase totals module='+re.escape(MODULE)+r' target=x86_64-unknown-linux-gnu route=indexed-assembly codegen_complete=1 clock_ok=1(?: |$)')
    _require(sum(bool(capture.match(line)) for line in text.splitlines())==1 and sum(bool(route.match(line)) for line in text.splitlines())==1,
             'actual selected worker did not complete strict indexed ASM')
    resources_record=_record(resources_path,LOG_LIMIT)
    raw=report._read_bound(resources_path,resources_record,LOG_LIMIT,keep=True)
    # Outer SIGTERM may interrupt the last sample. Ignore only an incomplete
    # final line, never a malformed complete row or a missing PID.
    rows=raw.split(b'\n')[:-1]
    observed=False
    for row in rows:
        item=transport._json(row)
        processes=item.get('processes')
        _require(type(processes) is list,'actual Stage2 resource row differs')
        actual={(r[0],r[2]) for r in processes if type(r) is list and len(r)==3}
        if (terminal['coordinator_pid'],owner['compiler']['path']) in actual and (terminal['pid'],owner['compiler']['path']) in actual:
            observed=True
    _require(observed,'actual Stage2 watchdog never observed selected root and worker image/PID together')
    return log_record,resources_record


def build_report(*,image_path,map_path,binding_path,stage_receipt_path,shared_receipt_path,bundle_manifest_path,lease,
                 owner_path,launch_path,terminal_path,log_path,resources_path,outer_guard_path,outer_owner_path):
    """Read only real original ASM terminal evidence, possibly relocated."""
    binding=transport.validate_transport(image_path,map_path,binding_path,stage_receipt_path,shared_receipt_path,bundle_manifest_path,lease)
    stage,_=_read(stage_receipt_path);shared,_=_read(shared_receipt_path);bundle_record=_record(bundle_manifest_path)
    owner,owner_record=_read(owner_path);coordinator,coordinator_record=_read(launch_path)
    terminal,terminal_record=_read(terminal_path)
    backend=owner.get('schema')==BACKEND_OWNER_SCHEMA
    sample_phase=report.ASM_BACKEND_PHASE if backend else report.PHASE
    owner_keys={'schema','status','producer','source','compiler','runtime','map_binding_sha256','argv','log_path','capture_dir'}
    if backend:
        owner_keys.add('phase')
        _require(owner.get('phase')==sample_phase,'ASM owner phase differs')
    report._keys(owner,owner_keys,'ASM stage owner')
    report._record(owner['compiler']);_runtime_bound(owner['runtime'],stage)
    source=_source_bound(owner['source'],binding,stage,shared)
    _require(owner['schema']==(BACKEND_OWNER_SCHEMA if backend else OWNER_SCHEMA) and owner['status']=='prepared' and owner['producer']==lease==binding['producer']
             and owner['map_binding_sha256']==_record(binding_path)['sha256']
             and owner['compiler']=={'path':binding['compiler_producer_path'],'sha256':binding['compiler_sha256'],'bytes':binding['compiler_bytes']},
             'ASM owner image/source/map/lease differs')
    argv=owner['argv']
    _require(type(argv) is list and len(argv)==7 and argv[:4]==[owner['compiler']['path'],'--backend','self','--ir-scaffold=on']
             and argv[4].endswith('/'+ENTRY) and argv[5]=='-o' and report._path(argv[4]) and report._path(argv[6])
             and report._path(owner['log_path']) and report._path(owner['capture_dir'])
             and owner['log_path']==str(Path(argv[6]).parent/'stage2.log'),'ASM owner original command differs')
    report._keys(coordinator,{'schema','status','owner_sha256','pid','argv'},'ASM coordinator launch')
    _require(coordinator['schema']==COORDINATOR_SCHEMA and coordinator['status']=='launched'
             and coordinator['owner_sha256']==owner_record['sha256'] and coordinator['argv']==argv
             and report._uint(coordinator['pid']) and coordinator['pid']>0,'ASM coordinator actual Popen differs')
    terminal_keys={'schema','status','module','index','pid','coordinator_pid','attempt_token','argv','returncode','artifact_kind',
                   'compiler_image_sha256','source_commit','source_sha256','files'}
    if backend:
        terminal_keys.add('phase')
        _require(terminal.get('phase')==sample_phase,'ASM terminal phase differs')
    report._keys(terminal,terminal_keys,'ASM selected terminal')
    index=terminal['index'];pid=terminal['pid']
    _require(terminal['schema']==(BACKEND_TERMINAL_SCHEMA if backend else TERMINAL_SCHEMA) and terminal['status']=='ok' and terminal['module']==MODULE
             and report._uint(index) and report._uint(pid) and pid>0 and pid!=coordinator['pid']
             and terminal['coordinator_pid']==coordinator['pid'] and type(terminal['returncode']) is int and terminal['returncode']==0
             and terminal['artifact_kind']=='ASM' and bundle.valid_digest(terminal['attempt_token'])
             and terminal['compiler_image_sha256']==binding['compiler_sha256'] and terminal['source_commit']==binding['source']['commit']
             and terminal['source_sha256']==binding['source']['source_sha256'],'ASM parent terminal differs')
    files=terminal['files'];report._keys(files,{'manifest','source','ast','exports','result','artifact','sample','fallback'},'ASM selected files')
    _require(len({v['name'] for v in files.values()})==8 and sum(v['bytes'] for v in files.values())<=LIMIT,'ASM capture exceeds byte bound or aliases')
    directory=Path(terminal_path).parent
    manifest_data=_captured_file(directory,files['manifest'],report.MAX_MANIFEST_BYTES,keep=True)
    paths=report._manifest(manifest_data,index,MODULE)
    _require(terminal['argv']==[owner['compiler']['path'],'--pcc-python-multi-codegen-worker',files['manifest']['path']],
             'actual original selected argv differs')
    for key in ('source','ast','exports','result'):
        _require(files[key]['path']==paths[key],'ASM captured original input/result differs')
    for key in ('source','ast','exports'):
        _captured_file(directory,files[key],report.MAX_INPUT_BYTES)
    result=_captured_file(directory,files['result'],report.MAX_MANIFEST_BYTES,keep=True)
    asm=str(Path(paths['ir_dir'])/f'module_{index}.direct.s')
    _require(result.endswith(b'\n') and b'\n' not in result[:-1] and b'\r' not in result,'ASM terminal row incomplete')
    fields=result[:-1].decode('utf-8').split('\t')
    _require(len(fields)==12 and fields[:5]==['OK',str(index),MODULE,'0','0']
             and fields[6]==paths['ir'] and fields[-2:]==['ASM',asm] and files['artifact']['path']==asm,'actual original ASM row differs')
    for field in fields[5:6]+fields[7:10]:report._number(field,'ASM terminal phase')
    _captured_file(directory,files['artifact'],LIMIT)
    expected=str(Path(paths['ir_dir'])/f'worker-cpu-pc-{index}-{pid}.samples')
    _require(files['sample']['path']==expected and files['fallback']['path']==expected+'.asm-zero'
             and _captured_file(directory,files['fallback'],32,keep=True)==b'0\n','ASM zero fallback marker differs')
    samples=_captured_file(directory,files['sample'],report.MAX_SAMPLE_BYTES,keep=True)
    header=transport._json(samples.split(b'\n',1)[0])
    sample_meta={**files['sample'],'count':header['count'],'dropped':header['dropped']}
    pcs,dropped=report._samples(samples,{'module':MODULE,'index':index,'pid':pid,'manifest':files['manifest'],'sample':sample_meta},binding,asm=True,phase=sample_phase)
    log_record,resources_record=_observations(log_path,resources_path,owner,terminal)
    outer,outer_record=_read(outer_guard_path);outer_owner,outer_owner_record=_read(outer_owner_path)
    guard_env=outer.get('environment',{})
    original_root=str(Path(argv[4]).parents[1])
    _require(outer.get('schema')=='pcc.process_tree_sample.v1' and outer.get('status') in ('COMPLETE','TIMEOUT','MEMORY_LIMIT')
             and type(outer.get('returncode')) is int and type(outer.get('command')) is list and outer['command'][-1]==NODE
             and outer_owner.get('guard_result_sha256')==outer_record['sha256'] and _full_source(outer_owner.get('source'))==source
             and outer_owner.get('producer')==lease and outer_owner.get('manifest_sha256')==bundle_record['sha256']
             and outer.get('cwd')==original_root and outer.get('timeout_s')==INTEGRATION_SECONDS
             and type(guard_env) is dict and guard_env.get(MARKER)==('backend' if backend else '1')
             and guard_env.get('PCC_CI_STAGE1_MANIFEST_SHA256')==bundle_record['sha256']
             and guard_env.get('PCC_CI_STAGE1_MANIFEST')==str(Path(original_root)/transport.BUNDLE_MANIFEST)
             and guard_env.get('PCC_CURRENT_PCC1')==owner['compiler']['path']
             and guard_env.get('PCC_RUNTIME_ARCHIVE')==owner['runtime']['']['path']
             and guard_env.get('PCC_MARKER_PARTITION')=='bootstrap'
             and outer_owner.get('partition')=='bootstrap' and outer_owner.get('marker')=='integration'
             and outer_owner.get('platform')=='linux-x86_64' and outer_owner.get('timeout_s')==INTEGRATION_SECONDS
             and outer_owner.get('status') in ('PASS','FAIL')
             and (outer_owner['status']!='PASS' or (outer['status']=='COMPLETE' and outer['returncode']==0)),
             'ordinary outer bootstrap guard/terminal receipt differs')
    gc=guard_env.get('PCC_PROFILE_WORKER_GC','0')
    gc_detail=guard_env.get('PCC_PROFILE_WORKER_GC_DETAIL','0')
    _require(gc in ('0','1') and gc_detail in ('0','1') and (gc_detail=='0' or gc=='1'),
             'actual outer GC recording flags differ')
    totals,unique,ambiguous,unknown=report._attribute(image_path,map_path,binding,pcs)
    return {'schema':BACKEND_REPORT_SCHEMA if backend else REPORT_SCHEMA,'status':'ok' if pcs else 'no_samples','producer':lease,'source':source,
            'compiler_sha256':binding['compiler_sha256'],'map_sha256':binding['map_sha256'],'map_binding_sha256':owner['map_binding_sha256'],
            'owner_sha256':owner_record['sha256'],'coordinator_sha256':coordinator_record['sha256'],'terminal_sha256':terminal_record['sha256'],
            'outer_guard_sha256':outer_record['sha256'],'outer_owner_sha256':outer_owner_record['sha256'],
            'outer_guard_status':outer['status'],'outer_guard_returncode':outer['returncode'],'outer_owner_status':outer_owner['status'],
            'stage_log_sha256':log_record['sha256'],'stage_resources_sha256':resources_record['sha256'],
            'module':MODULE,'index':index,'pid':pid,'coordinator_pid':coordinator['pid'],'artifact_kind':'ASM','phase':sample_phase,
            'artifact_sha256':files['artifact']['sha256'],'input_sha256':{k:files[k]['sha256'] for k in ('manifest','source','ast','exports')},
            'sample_sha256':files['sample']['sha256'],'period_ns':report.ASM_BACKEND_PERIOD_NS if backend else report.ASM_PERIOD_NS,'capacity':report.CAPACITY,
            'worker_gc_recording':{'gc':gc=='1','detail':gc_detail=='1'},
            'capture_censored':bool(dropped),'counts':{'stored':len(pcs),'dropped':dropped,**totals},
            'unique_functions':unique,'ambiguous_pcs':ambiguous,'unknown_pcs':unknown,
            'scope':'Original selected worker CPU-PC sample counts only, including enabled diagnostic overhead; dropped samples censor the captured prefix. Outer bootstrap outcome unchanged; no speed, exact exclusive CPU time or IPC claim.'}


def _publish_transport(work,destination,lease,result,terminal,owner_path,launch_path,terminal_path,log,resources,outer,outer_owner):
    out=work/'export';out.mkdir(mode=0o700,exist_ok=False)
    inputs=[('owner.json',owner_path),('launch.json',launch_path),('selected/terminal.json',terminal_path),
            ('stage2.log',log),('stage2.resources.jsonl',resources),('outer-guard.json',outer),('outer-owner.json',outer_owner)]
    inputs.extend(('selected/'+row['name'],terminal_path.parent/row['name']) for row in terminal['files'].values())
    records=[(name,path,_record(path,LIMIT)) for name,path in inputs]
    _require(len({name for name,_,_ in records})==len(records) and sum(r['bytes'] for _,_,r in records)<=LIMIT,
             'ASM diagnostic transport exceeds bound')
    (out/'selected').mkdir(mode=0o700)
    for name,path,rec in records:
        stream,info=transport._checked_open(path,LIMIT)
        with stream,(out/name).open('xb') as dest:
            shutil.copyfileobj(stream,dest,1024*1024);transport._unchanged(path,stream,info)
        _require(_record(out/name)['sha256']==rec['sha256'],'ASM transport copy differs')
    launch._write_new(out/'report.json',result)
    _require(sum(p.stat().st_size for p in out.rglob('*') if p.is_file())<=LIMIT and not os.path.lexists(destination),'ASM report exceeds bound or destination exists')
    launch._write_new(out/'manifest.json',{'schema':'pcc.ci-stage2-worker-cpu-asm.v1','status':'ok','producer':lease,
                      'source':result['source'],'outer_guard_status':result['outer_guard_status'],
                      'files':[{**rec,'name':name} for name,_,rec in records]+[{**_record(out/'report.json'),'name':'report.json'}]})
    _require(sum(p.stat().st_size for p in out.rglob('*') if p.is_file())<=LIMIT,'ASM diagnostic final byte cap exceeded')
    os.rename(out,destination)


def main():
    from scripts import bootstrap_platform
    args=_paths()
    refusal=_prepare_refusal()
    _require(refusal is None,'ASM prepare refusal present; no selected success admission')
    owner_path=WORK/'owner.json';launch_path=WORK/'launch.json'
    owner,_=_read(owner_path);terminal_path=WORK/'selected/terminal.json'
    terminal,_=_read(terminal_path)
    log=Path(owner['log_path']);resources=log.with_suffix('.resources.jsonl')
    outer=ROOT/'build/bootstrap-owner/pytest/result.json';outer_owner=ROOT/'build/bootstrap-owner/receipt.json'
    _require(log==ROOT/'build/platform-bootstrap/gc0/stage2.log' and owner['capture_dir']==str(terminal_path.parent)
             and owner['source']==bootstrap_platform.source_identity()
             and owner['compiler']==_record(args['image_path'])
             and owner['runtime']==_runtime_records(Path(owner['runtime']['']['path'])),
             'actual source/image/runtime changed after original bootstrap')
    manifest_data=_captured_file(terminal_path.parent,terminal['files']['manifest'],report.MAX_MANIFEST_BYTES,keep=True)
    launch._source_graph(manifest_data,str(ROOT/ENTRY))
    result=build_report(**args,owner_path=owner_path,launch_path=launch_path,terminal_path=terminal_path,log_path=log,
                        resources_path=resources,outer_guard_path=outer,outer_owner_path=outer_owner)
    # Revalidate current tracked selected source, not a path supplied only by
    # the native receipt. Original AST/exports remain exact prelaunch hashes.
    _require(terminal['files']['source']['path']==str(ROOT/'pcc/frontends/python/codegen/class_gen.py')
             and _record(terminal['files']['source']['path'])=={k:terminal['files']['source'][k] for k in report._FILE_KEYS},
             'actual selected source changed after original worker')
    _publish_transport(WORK,EXPORT,args['lease'],result,terminal,owner_path,launch_path,terminal_path,log,resources,outer,outer_owner)
    print('Original Stage2 ASM capture:',result['module'],result['counts'],'outer',result['outer_guard_status'])
    return 0

def optional_ci():
    """Report only absent selected-terminal evidence as an optional unavailable.

    A present terminal is a claim requiring the unchanged strict validator;
    malformed or incomplete evidence and unexpected failures fail the step.
    The enclosing bootstrap owner outcome is never changed by this wrapper.
    """
    output = Path(os.environ["GITHUB_OUTPUT"])
    _require(not os.path.lexists(EXPORT), "refuse a prior ASM diagnostic export")
    terminal = WORK / "selected/terminal.json"
    try:
        terminal.lstat()
    except FileNotFoundError:
        refusal=_prepare_refusal()
        if refusal is None:
            print("Original Stage2 ASM capture unavailable: no selected terminal receipt")
        else:
            print("Original Stage2 ASM capture unavailable: prepare refused at "
                  +refusal['phase']+" ("+refusal['error_type']+")")
        ready = False
    else:
        _require(main() == 0, "ASM diagnostic validation failed")
        _require((EXPORT / "manifest.json").is_file(), "ASM diagnostic export is missing")
        ready = True
    with output.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write("ready=" + ("true" if ready else "false") + "\n")
    return 0


if __name__=='__main__':
    if sys.argv[1:] == ["--optional-ci"]:
        raise SystemExit(optional_ci())
    _require(not sys.argv[1:], "unexpected ASM diagnostic arguments")
    raise SystemExit(main())
