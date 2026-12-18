#!/usr/bin/env python3
"""Run one explicitly admitted native worker CPU-PC diagnostic with exact controls.

The input is an independently recorded successful same-image native coordinator
capture (ordinary deferred V4 manifest and frozen inputs), not a fabricated
manifest or a request to run arbitrary commands. The capture producer is a
separate owner. This tool does not build or download a compiler, prepare a
source graph, dispatch CI, or change ordinary compiler defaults.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts import bootstrap_platform
from scripts import ci_stage1_function_map as transport
from scripts import ci_stage1_bundle as bundle
from scripts import pcc_worker_cpu_pc_report as report
from scripts import verify_pcc1_platform as platform_verifier
from scripts import run_pcc_compile_ab as compile_ab

CAPTURE_SCHEMA = 'pcc.worker-cpu-pc-capture.v1'
CHILD_SCHEMA = 'pcc.worker-cpu-pc-child.v1'
CAMPAIGN_SCHEMA = 'pcc.worker-cpu-pc-campaign.v1'
_CAPTURE_KEYS = {'schema','status','producer','source','compiler','runtime','argv','guard','plan','manifest','inputs','module','index'}
_RUNTIME_SUFFIXES = ('','.provenance.json','.capi_syms')
_MODES = ('host-off','native-off','native-on')
_WORKER_FLAG = '--pcc-python-multi-codegen-worker'


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _path(path):
    p = Path(path)
    _require(report._path(str(p)) and p.resolve(strict=True) == p,
             'local diagnostic path must be canonical and not aliased')
    return p


def _identity(path, limit=bundle.MAX_FILE):
    path = _path(path)
    stream, info = transport._checked_open(path, limit)
    with stream:
        _require(info.st_nlink == 1, 'diagnostic input must have one owning path')
        h = hashlib.sha256(); size = 0
        while chunk := stream.read(1024*1024):
            h.update(chunk); size += len(chunk)
        transport._unchanged(path, stream, info)
    _require(size == info.st_size, 'diagnostic input size changed')
    return {'path':str(path),'sha256':h.hexdigest(),'bytes':size}


def _bound(record, limit, *, keep=False, extra=()):
    report._record(record, extra)
    path = _path(record['path'])
    _require(_identity(path, limit) == {k:record[k] for k in report._FILE_KEYS}, 'local bound input bytes differ')
    return report._read_bound(path, record, limit, extra=extra, keep=keep)


def _receipt(path):
    record=_identity(path,transport.MAX_RECEIPT_BYTES)
    value=transport._json(report._read_bound(path,record,transport.MAX_RECEIPT_BYTES,keep=True))
    _require(type(value) is dict,'diagnostic receipt is not an object')
    return value


def _write_new(path, value):
    with Path(path).open('x',encoding='utf-8') as stream:
        stream.write(json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n')


def _source_graph(data, entry_path):
    # The complete actual source graph must belong to this clean checkout;
    # first version deliberately does not relocate captured source paths.
    tracked = {os.fsdecode(x) for x in subprocess.check_output(
        ['git','ls-files','-z','--cached'],cwd=ROOT).split(b'\0') if x}
    paths = set()
    for row in data.decode('utf-8').splitlines():
        fields=row.split('\t')
        if len(fields)==3 and fields[0].isdigit():
            p=_path(fields[2]); _require(p.is_relative_to(ROOT), 'worker source graph escapes exact checkout')
            _require(p.relative_to(ROOT).as_posix() in tracked, 'worker source is not tracked in exact checkout')
            paths.add(str(p))
    _require(entry_path in paths, 'capture entry is not in actual worker source graph')


def admit_capture(*, image_path,map_path,binding_path,stage_receipt_path,shared_receipt_path,bundle_manifest_path,lease,capture_path,runtime_path):
    binding = transport.validate_transport(image_path,map_path,binding_path,stage_receipt_path,shared_receipt_path,bundle_manifest_path,lease)
    binding_record=_identity(binding_path,transport.MAX_RECEIPT_BYTES)
    _require(_receipt(binding_path)==binding,'map binding changed during admission')
    capture_record=_identity(capture_path,transport.MAX_RECEIPT_BYTES)
    capture=transport._json(report._read_bound(capture_path,capture_record,transport.MAX_RECEIPT_BYTES,keep=True))
    report._keys(capture,_CAPTURE_KEYS,'independent capture')
    _require(capture['schema']==CAPTURE_SCHEMA and capture['status']=='ok' and capture['producer']==lease==binding['producer']
             and capture['source']==binding['source']==bootstrap_platform.source_identity(), 'capture lease, source or status differs')
    image=_identity(image_path)
    compiler=capture['compiler'];report._record(compiler,('post_sha256',))
    _require({k:compiler[k] for k in report._FILE_KEYS}==image and compiler['post_sha256']==image['sha256']==binding['compiler_sha256']
             and image['bytes']==binding['compiler_bytes'] and os.access(image_path,os.X_OK), 'actual captured compiler differs')
    runtime=_path(runtime_path)
    _require(runtime.name=='libpy_runtime_pcc_py.a', 'exact runtime archive name required')
    runtime_records=capture['runtime'];report._keys(runtime_records,set(_RUNTIME_SUFFIXES),'capture runtime triplet')
    stage=_receipt(stage_receipt_path)
    for suffix in _RUNTIME_SUFFIXES:
        record=runtime_records[suffix]
        _require(record['path']==str(runtime)+suffix and record['sha256']==stage['runtime']['hashes'][suffix], 'capture runtime differs from Stage1 bundle')
        _bound(record,bundle.MAX_FILE)
    runtime_proof=platform_verifier.verify_runtime_archive(runtime,source_root=ROOT,threads=True,refcount='atomic')
    _require(runtime_proof['source_identity']==binding['source'], 'actual runtime source differs')
    index,module=capture['index'],capture['module']
    _require(report._uint(index) and report._text(module), 'capture selected module differs')
    manifest_data=_bound(capture['manifest'],report.MAX_MANIFEST_BYTES,keep=True)
    paths=report._manifest(manifest_data,index,module)
    report._keys(capture['inputs'],{'ast','exports','source'},'capture frozen inputs')
    for key,record in capture['inputs'].items():
        _require(record['path']==paths[key], 'capture input path differs from original manifest')
        _bound(record,report.MAX_INPUT_BYTES)
    plan_data=_bound(capture['plan'],report.MAX_MANIFEST_BYTES,keep=True)
    _require(plan_data.endswith(b'\n') and b'\r' not in plan_data and b'\0' not in plan_data,'invalid capture plan')
    plan=plan_data.decode('utf-8').splitlines()
    _require(len(plan)>=13 and plan[0]=='pcc.frontend-codegen-plan.v2' and plan[1]==image['path'] and plan[3]==str(runtime)
             and plan[6]==paths['ir_dir'] and plan[11]=='pidx-pco-v1', 'actual deferred capture plan differs')
    count=report._number(plan[7],'capture module count'); oversized=report._number(plan[8],'capture oversized count')
    _require(0<count and oversized<=count and plan[9] in ('1','2') and report._number(plan[10],'capture worker count')==count
             and len(plan)==12+count and len(set(plan[12:]))==count and capture['manifest']['path'] in plan[12:]
             and all(report._path(p) for p in plan[1:7]+plan[12:]), 'selected manifest is not in actual deferred plan')
    argv=capture['argv']
    _require(type(argv) is list and len(argv)==7 and argv[:4]==[image['path'],'--backend','self','--ir-scaffold=on']
             and argv[5:]==['-o',plan[2]] and report._path(argv[4]), 'capture coordinator command differs')
    _source_graph(manifest_data,argv[4])
    guard=transport._json(_bound(capture['guard'],transport.MAX_RECEIPT_BYTES,keep=True))
    _require(guard.get('schema')=='pcc.process_tree_sample.v1' and guard.get('status')=='COMPLETE' and type(guard.get('returncode')) is int
             and guard['returncode']==0 and guard.get('command')==argv and not guard.get('post_exit_cleanup_pids'), 'actual capture coordinator failed')
    environment=guard.get('environment')
    _require(type(environment) is dict and environment.get('PCC_DEFER_FRONTEND_CODEGEN_PLAN')==capture['plan']['path']
             and environment.get('PCC_DEFER_FRONTEND_OUTPUT')==plan[2] and environment.get('PCC_RUNTIME_ARCHIVE')==str(runtime),
             'actual capture coordinator did not own deferred plan')
    return {'binding':binding,'binding_record':binding_record,'capture':capture,'capture_record':capture_record,
            'manifest_data':manifest_data,'paths':paths,'image':image,'runtime_path':str(runtime),'transport_paths':
            dict(image_path=image_path,map_path=map_path,binding_path=binding_path,stage_receipt_path=stage_receipt_path,
                 shared_receipt_path=shared_receipt_path,bundle_manifest_path=bundle_manifest_path,lease=lease)}


def rewrite_manifest(admitted,directory):
    directory=_path(directory); artifacts=_path(directory/'artifacts')
    _require(artifacts.is_dir() and not any(artifacts.iterdir()), 'arm artifact directory is not fresh')
    manifest=directory/'worker.manifest'; lines=admitted['manifest_data'].splitlines(keepends=True)
    _require(not os.path.lexists(directory/'worker.tsv'), 'arm result already exists')
    lines[1]=os.fsencode(directory/'worker.tsv')+b'\n';lines[2]=os.fsencode(artifacts)+b'\n'
    with manifest.open('xb') as stream:stream.write(b''.join(lines))
    report._manifest(manifest.read_bytes(),admitted['capture']['index'],admitted['capture']['module'])
    return manifest


def arm_environment(admitted,directory,manifest,*,mode):
    _require(mode in _MODES,'invalid diagnostic arm')
    directory=_path(directory)
    for name in ('home','tmp','cache','pycache'):
        p=directory/name
        if not p.exists():p.mkdir(mode=0o700)
        _require(p.is_dir() and not p.is_symlink(),'invalid private arm directory')
    env={'PATH':'/usr/bin:/bin','HOME':str(directory/'home'),'LANG':'C.UTF-8','TMPDIR':str(directory/'tmp'),
         'XDG_CACHE_HOME':str(directory/'cache'),'PYTHONPYCACHEPREFIX':str(directory/'pycache'),'PYTHONDONTWRITEBYTECODE':'1',
         'PYTHONHASHSEED':'0','PYTHONPATH':str(ROOT),'PCC_SOURCE_ROOT':str(ROOT),'PCC_REPO_ROOT':str(ROOT),'PCC_PACKAGE_SITE':str(ROOT),
         'PCC_RUNTIME_ARCHIVE':admitted['runtime_path'],'PCC_RUNTIME_DIR':str(ROOT/'pcc/runtime'),'PCC_RUNTIME_BUILD':'owned',
         'PCC_RUNTIME_HIGH':'py','PCC_RUNTIME_CC':'pcc','PCC_REFCOUNT_KIND':'atomic','PCC_THREADS':'1','PCC_WITH_THREADS':'1',
         'PCC_NO_AUTO_PCC1':'1','PCC_TEST_NO_NATIVE_PROVISIONING':'1','PCC_SELF_LINK':'pcc','PCC_SELF_OBJ':'pcc','PCC_IR_TO_OBJ_EMITTER':'pcc',
         'PCC_PYTHON_IR_PASSES':'off','PCC_PY_FRONTEND_IR_CACHE':'0','PCC_SELF_BACKEND_OBJECT_CACHE':'0','PCC_PY_FRONTEND_JOBS':'1',
         'PCC_SELF_BACKEND_JOBS':'1','PCC_PY_FRONTEND_IN_PROCESS_CODEGEN':'0','PCC_DIRECT_INDEXED_KERNEL_CAPTURE':'1',
         'PCC_DIRECT_INDEXED_KERNEL_EMIT':'1','PCC_DIRECT_INDEXED_KERNEL_FUSE_USES':'1','PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND':'1',
         'PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK':'1','PCC_DIRECT_INDEXED_NATIVE_OBJECT':'1','PCC_DIRECT_INDEXED_SIDECAR':'0',
         'PCC_PY_FRONTEND_WORKER_TIMING':'1','PCC_PROFILE_WORKER_GC':'0','PCC_PROFILE_WORKER_GC_DETAIL':'0'}
    if mode!='host-off':
        env.update(PCC_HOST_PCC='/usr/bin/false',PCC_HOST_PYTHON='/usr/bin/false',PCC_RUNTIME_CC='/usr/bin/false',PCC_TEST_COMPILER_ROUTED='1')
    if mode=='native-on':
        c=admitted['capture']; prefix='PCC_PROFILE_WORKER_CPU_PC'
        env.update({prefix:'1',prefix+'_MODULE':c['module'],prefix+'_INDEX':str(c['index']),prefix+'_MANIFEST':str(manifest),
                    prefix+'_IMAGE_SHA256':admitted['image']['sha256'],prefix+'_SOURCE_COMMIT':c['source']['commit'],
                    prefix+'_SOURCE_SHA256':c['source']['source_sha256'],prefix+'_MANIFEST_SHA256':_identity(manifest,report.MAX_MANIFEST_BYTES)['sha256']})
    return env


def _worker_argv(argv):
    _require(type(argv) is list and ((len(argv)==3 and argv[1]==_WORKER_FLAG) or
             (len(argv)==6 and argv[1:5]==['-P','-m','pcc',_WORKER_FLAG] and Path(argv[0]).resolve()==Path(sys.executable).resolve())),
             'only exact owned worker argv is permitted')
    _path(argv[0]);_path(argv[-1]);_require(os.access(argv[0],os.X_OK),'worker executable not executable')


def measure_owned_child(receipt_path,argv):
    """Private wait4 observer inside the existing resource guard, never a shell."""
    _worker_argv(argv)
    _require(not os.path.lexists(receipt_path),'child receipt already exists')
    start=time.monotonic(); process=subprocess.Popen(argv,cwd=ROOT)
    pid,status,usage=os.wait4(process.pid,0); process.returncode=os.waitstatus_to_exitcode(status)
    _require(pid==process.pid,'wait4 returned unexpected child')
    _write_new(receipt_path,{'schema':CHILD_SCHEMA,'pid':pid,'argv':argv,'returncode':process.returncode,
                             'wall_s':time.monotonic()-start,'cpu_user_s':usage.ru_utime,'cpu_system_s':usage.ru_stime,
                             'maxrss_kib':usage.ru_maxrss})
    return process.returncode if process.returncode>=0 else 128-process.returncode


def run_owned_guard(directory,argv,environment,*,cpu,timeout,rss_limit,reserve,hold_lock):
    _worker_argv(argv);directory=_path(directory)
    # The child is pinned with taskset to one CPU of this process's affinity.
    _require(sys.platform.startswith('linux'),'the CPU-PC guard pins its child with Linux taskset')
    _require(type(cpu) is int and cpu in os.sched_getaffinity(0) and 0<timeout<=120 and 0<rss_limit<=1073741824
             and reserve>=2147483648,'invalid diagnostic resource bounds')
    child_path=directory/'child.json';guard_path=directory/'guard.json'
    command=[str(Path(sys.executable).resolve()),str(ROOT/'scripts/run_process_tree_sample.py'),'--result',str(guard_path),
             '--samples',str(directory/'rss.tsv'),'--stdout',str(directory/'stdout'),'--stderr',str(directory/'stderr'),
             '--cwd',str(ROOT),'--timeout',str(timeout),'--max-tree-rss-bytes',str(rss_limit),'--linux-physical-preflight-reserve-bytes',str(reserve)]
    # Campaign owns the exact existing performance lock across all three arms.
    # A caller already holding it must not recursively acquire the same lock.
    command.append('--performance-lock' if hold_lock else '--no-performance-lock')
    command.extend(['--','/usr/bin/taskset','-c',str(cpu),str(Path(sys.executable).resolve()),str(Path(__file__).resolve()),
                    '--measure-owned-child',str(child_path),'--',*argv])
    completed=subprocess.run(command,cwd=ROOT,env=environment,check=False)
    _require(completed.returncode==0,'actual worker guard failed or child exited nonzero')
    child=_receipt(child_path);guard=_receipt(guard_path)
    _require(child.get('schema')==CHILD_SCHEMA and child.get('argv')==argv and child.get('returncode')==0 and report._uint(child.get('pid'))
             and child['pid']>0 and guard.get('schema')=='pcc.process_tree_sample.v1' and guard.get('status')=='COMPLETE'
             and guard.get('returncode')==0 and not guard.get('post_exit_cleanup_pids'), 'actual child or guard terminal differs')
    largest=guard.get('largest_process_observed',{});_require(guard['command'][-len(argv):]==argv and largest.get('pid')==child['pid']
             and largest.get('command')==' '.join(argv) and argv[-1] in largest.get('manifest_paths',[]),'guard did not observe actual child PID/argv/manifest')
    return {'child':child,'child_receipt':_identity(child_path,transport.MAX_RECEIPT_BYTES),'guard':_identity(guard_path,transport.MAX_RECEIPT_BYTES)}


def _finish_arm(admitted,directory,manifest,argv,observed,mode,manifest_before):
    c=admitted['capture']; index,module=c['index'],c['module']
    _require(_identity(manifest,report.MAX_MANIFEST_BYTES)==manifest_before,'worker manifest changed during arm')
    paths=report._manifest(_bound(manifest_before,report.MAX_MANIFEST_BYTES,keep=True),index,module)
    result=_identity(paths['result'],report.MAX_MANIFEST_BYTES);report._result(_bound(result,report.MAX_MANIFEST_BYTES,keep=True),paths,index,module)
    artifact=_identity(paths['artifact']);prefix=report._read_bound(paths['artifact'],artifact,bundle.MAX_FILE,prefix=64)
    _require(len(prefix)==64 and prefix[:7]==b'\x7fELF\x02\x01\x01' and struct.unpack_from('<HHI',prefix,16)==(1,62,1),'actual terminal artifact is not x64 PCO')
    samples=list(Path(paths['ir_dir']).glob('worker-cpu-pc-*.samples*'))
    arm={'mode':mode,'argv':argv,'manifest':manifest_before,'result':result,'artifact':{**artifact,'kind':'PCO'},**observed}
    if mode!='native-on':
        _require(not samples,'OFF arm emitted worker PC evidence')
        return arm,None
    pid=observed['child']['pid'];expected=Path(paths['ir_dir'])/f'worker-cpu-pc-{index}-{pid}.samples'
    _require(samples==[expected],'ON arm lacks exact unique complete sample for observed child')
    sample=_identity(expected,report.MAX_SAMPLE_BYTES);raw=_bound(sample,report.MAX_SAMPLE_BYTES,keep=True);header=transport._json(raw.split(b'\n',1)[0])
    sample.update(count=header['count'],dropped=header['dropped'])
    launch={'schema':report.LAUNCH_SCHEMA,'status':'ok','producer':c['producer'],'source':c['source'],
            'compiler':{**admitted['image'],'post_sha256':_identity(admitted['image']['path'])['sha256']},
            'map_binding_sha256':admitted['binding_record']['sha256'],'argv':argv,'pid':pid,'module':module,'index':index,'phase':report.PHASE,
            'manifest':manifest_before,'inputs':c['inputs'],'sample':sample,
            'terminal':{'returncode':0,'guard':observed['guard'],'result':result,'artifact':arm['artifact']}}
    report._samples(raw,launch,admitted['binding'])
    return arm,launch


def run_campaign(*,output_dir,cpu,timeout=120,rss_limit=1073741824,reserve=2147483648,**capture_args):
    admitted=admit_capture(**capture_args)
    output=Path(output_dir);_require(report._path(str(output)) and output.parent.resolve(strict=True)==output.parent,'noncanonical output directory')
    output.mkdir(mode=0o700,exist_ok=False)
    arms=[]; launch=None
    with compile_ab._performance_lock():
        for mode in _MODES:
            d=output/mode;d.mkdir(mode=0o700);(d/'artifacts').mkdir(mode=0o700)
            manifest=rewrite_manifest(admitted,d);before=_identity(manifest,report.MAX_MANIFEST_BYTES)
            argv=([str(Path(sys.executable).resolve()),'-P','-m','pcc'] if mode=='host-off' else [admitted['image']['path']])+[_WORKER_FLAG,str(manifest)]
            observed=run_owned_guard(d,argv,arm_environment(admitted,d,manifest,mode=mode),cpu=cpu,timeout=timeout,rss_limit=rss_limit,reserve=reserve,hold_lock=False)
            arm,maybe=_finish_arm(admitted,d,manifest,argv,observed,mode,before);arms.append(arm)
            if maybe is not None:launch=maybe
            # Independently re-admit all actual capture inputs and source.
            post=admit_capture(**capture_args)
            _require(post==admitted,'actual capture inputs changed during campaign')
        _require(len({(a['artifact']['sha256'],a['artifact']['bytes']) for a in arms})==1 and launch is not None,
                 'actual host/native OFF/ON PCO outputs differ')
        for arm in arms:
            for key,limit in (('manifest',report.MAX_MANIFEST_BYTES),('result',report.MAX_MANIFEST_BYTES),
                              ('guard',transport.MAX_RECEIPT_BYTES),('child_receipt',transport.MAX_RECEIPT_BYTES)):
                _bound(arm[key],limit)
            _bound(arm['artifact'],bundle.MAX_FILE,extra=('kind',))
        partial=output/'launch.json.partial';_write_new(partial,launch)
        c=admitted['capture']; terminal=launch['terminal']
        attribution=report.build_report(**admitted['transport_paths'],launch_path=partial,manifest_path=launch['manifest']['path'],
                   ast_path=c['inputs']['ast']['path'],exports_path=c['inputs']['exports']['path'],source_path=c['inputs']['source']['path'],
                   sample_path=launch['sample']['path'],guard_path=terminal['guard']['path'],result_path=terminal['result']['path'],artifact_path=terminal['artifact']['path'])
        summary={'schema':CAMPAIGN_SCHEMA,'status':'ok','capture':admitted['capture_record'],'source':c['source'],
                 'producer':c['producer'],'arms':arms,'attribution_status':attribution['status'],'scope':'one actual worker; controls, not formal whole-stage timing'}
        _write_new(output/'report.json',attribution);_write_new(output/'campaign.json',summary)
        _require(not os.path.lexists(output/'launch.json'),'launch receipt already exists')
        os.replace(partial,output/'launch.json')
    return summary


def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv)
    if len(argv)>=4 and argv[0]=='--measure-owned-child' and argv[2]=='--':
        return measure_owned_child(argv[1],argv[3:])
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('image','map','binding','stage_receipt','shared_receipt','bundle_manifest','capture','runtime','output_dir'):
        parser.add_argument('--'+name.replace('_','-'),required=True,type=Path)
    parser.add_argument('--repository',required=True);parser.add_argument('--run-id',required=True,type=int)
    parser.add_argument('--run-attempt',required=True,type=int);parser.add_argument('--commit',required=True)
    parser.add_argument('--cpu',required=True,type=int)
    args=parser.parse_args(argv)
    lease={'repository':args.repository,'workflow':'.github/workflows/pcc1-package-parity.yml','run_id':args.run_id,
           'run_attempt':args.run_attempt,'sha':args.commit}
    paths={name+'_path':getattr(args,name) for name in ('image','map','binding','stage_receipt','shared_receipt','bundle_manifest','capture','runtime')}
    print(json.dumps(run_campaign(**paths,lease=lease,output_dir=args.output_dir,cpu=args.cpu),sort_keys=True))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
