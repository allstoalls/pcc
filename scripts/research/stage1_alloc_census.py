"""Opt-in in-job original-input native allocation diagnostic. Never production archive."""
from __future__ import annotations
import hashlib,json,os,shutil,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from scripts import host_stage1_pco_capture as cap,ci_stage1_pco_inputs as transport,ci_stage1_bundle as bundle,ci_stage1_function_map as fm,verify_pcc1_platform as verify
from alloc_census_sources import OWNERS,overlay_source
TARGET='x86_64-unknown-linux-gnu';MODULE='pcc.frontends.python.codegen.class_gen';GIB=1024**3
need=cap.need
sha=lambda p:cap.file_sha(Path(p),2*GIB)
def write(p,v):
    with Path(p).open('x',encoding='utf8')as f:json.dump(v,f,indent=2,sort_keys=True);f.write('\n')
def admit(root,lease):
    paths,_=bundle.layout('linux-x86_64');image=root/paths['compiler'];mapping=Path(str(image)+fm.SUFFIX);stage=root/bundle.STAGE;shared_path=root/paths['shared_receipt'];manifest=root/fm.BUNDLE_MANIFEST;binding_path=root/fm.OUTPUT_DIR/'receipt.json';map_export=root/fm.OUTPUT_DIR/'function-map.jsonl';directory=image.parent/cap.DIRECTORY
    binding=fm.validate_transport(image,map_export,binding_path,stage,shared_path,manifest,lease);bm,bmsha=cap.read_json(manifest);bundle.validate_receipts(root,bm);need(bmsha==binding['bundle_manifest_sha256'],'bundle identity');shared,_=cap.read_json(shared_path);row,hashes=transport.validate_capture(root,directory,image,mapping,binding,shared)
    private=directory/'relink-private';r,_=cap.read_json(private/'receipt.json');need(set(r)=={'schema','setup_sha256','capture_sha256','manifest_sha256','inputs'}and r['schema']=='pcc.stage1-relink-private.v1'and r['setup_sha256']==hashes['setup_sha256']and r['capture_sha256']==hashes['capture_sha256'],'private relink identity');need(len(r['inputs'])==len(row['inputs']),'private input count')
    for i,(old,new) in enumerate(zip(row['inputs'],r['inputs'],strict=True)):
        need(set(new)==set(old)|{'retained_path'}and all(new[k]==v for k,v in old.items()),'private row identity');link=private/(str(i).zfill(5)+('.pco'if old['kind']=='PCO'else'.s'));need(new['retained_path']==str(link) and sha(link)==old['sha256'] and link.stat().st_size==old['bytes'],'private hardlink bytes')
    m=private/'ordered-inputs.txt';raw=cap.checked_bytes(m,cap.MANIFEST_CAP);expected=cap.manifest_bytes([dict(x,path=x['retained_path'])for x in r['inputs']]);need(raw==expected and sha(m)==r['manifest_sha256'],'private manifest')
    archive=Path(row['runtime']['path']);need(sha(archive)==row['archive_sha256'],'original runtime archive');return image,archive,directory,m,row,binding

def env_for(root,archive):
    return {'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONHASHSEED':'0','PYTHONDONTWRITEBYTECODE':'1','PYTHONPATH':str(root),'PCC_SOURCE_ROOT':str(root),'PCC_REPO_ROOT':str(root),'PCC_PACKAGE_SITE':str(root),'PCC_RUNTIME_DIR':str(root/'pcc/runtime'),'PCC_RUNTIME_ARCHIVE':str(archive),'PCC_BUILD_BACKEND':'self','PCC_RUNTIME_BUILD':'owned','PCC_RUNTIME_HIGH':'py','PCC_RUNTIME_CC':'pcc','PCC_REFCOUNT_KIND':'atomic','PCC_WITH_THREADS':'1','PCC_THREADS':'1','PCC_NO_AUTO_PCC1':'1','PCC_TEST_NO_NATIVE_PROVISIONING':'1','PCC_HOST_PCC':'/usr/bin/false','PCC_HOST_PYTHON':'/usr/bin/false','PCC_SELF_LINK':'pcc','PCC_SELF_OBJ':'pcc','PCC_IR_TO_OBJ_EMITTER':'pcc','PCC_PYTHON_IR_PASSES':'off','PCC_PY_FRONTEND_IR_CACHE':'0','PCC_SELF_BACKEND_OBJECT_CACHE':'0','PCC_PY_FRONTEND_JOBS':'1','PCC_SELF_BACKEND_JOBS':'1','PCC_PY_FRONTEND_IN_PROCESS_CODEGEN':'0','PCC_DIRECT_INDEXED_KERNEL_CAPTURE':'1','PCC_DIRECT_INDEXED_KERNEL_EMIT':'1','PCC_DIRECT_INDEXED_KERNEL_FUSE_USES':'1','PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND':'1','PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK':'1','PCC_DIRECT_INDEXED_NATIVE_OBJECT':'0','PCC_DIRECT_INDEXED_SIDECAR':'1','PCC_DIRECT_INLINE_ERROR_EDGE_CAPTURE':'0','PCC_PY_FRONTEND_WORKER_TIMING':'1','PCC_PROFILE_WORKER_GC':'0','PCC_PROFILE_WORKER_GC_DETAIL':'0'}
def c_helper_env(root,archive):
    """C helper goes through ordinary native C, not the Python PIDX worker mode."""
    worker=env_for(root,archive)
    keys=("PATH LANG PCC_SOURCE_ROOT PCC_REPO_ROOT PCC_PACKAGE_SITE PCC_RUNTIME_DIR "
          "PCC_RUNTIME_ARCHIVE PCC_BUILD_BACKEND PCC_RUNTIME_BUILD PCC_RUNTIME_HIGH "
          "PCC_RUNTIME_CC PCC_REFCOUNT_KIND PCC_WITH_THREADS PCC_THREADS PCC_NO_AUTO_PCC1 "
          "PCC_TEST_NO_NATIVE_PROVISIONING PCC_HOST_PCC PCC_HOST_PYTHON PCC_SELF_LINK "
          "PCC_SELF_OBJ PCC_IR_TO_OBJ_EMITTER PCC_PY_FRONTEND_IR_CACHE PCC_SELF_BACKEND_OBJECT_CACHE").split()
    return {key:worker[key] for key in keys}

def guard(root,work,name,args,env,seconds,rss):
    d=work/name;d.mkdir(exist_ok=False);e=dict(env);e.update(HOME=str(d/'home'),TMPDIR=str(d/'tmp'),XDG_CACHE_HOME=str(d/'cache'))
    for k in ('home','tmp','cache'):(d/k).mkdir()
    cmd=[sys.executable,'-B',str(root/'scripts/run_process_tree_sample.py'),'--result',str(d/'guard.json'),'--samples',str(d/'rss.tsv'),'--stdout',str(d/'stdout'),'--stderr',str(d/'stderr'),'--cwd',str(root),'--timeout',str(seconds),'--max-tree-rss-bytes',str(rss),'--linux-physical-preflight-reserve-bytes',str(2*GIB),'--performance-lock','--',*map(str,args)]
    ret=subprocess.run(cmd,env=e,cwd=root)
    g=json.loads((d/'guard.json').read_text())
    if ret.returncode!=0 or g['status']!='COMPLETE' or g['returncode']!=0:
        with (d/'stderr').open('rb') as stream:
            stream.seek(max(0,(d/'stderr').stat().st_size-1024))
            tail=stream.read().decode('utf8','replace')
        raise ValueError('diagnostic guard failed: '+name+' status='+str(g['status'])+' rc='+str(g['returncode'])+' stderr tail='+tail)
    return {'name':name,'guard_sha256':sha(d/'guard.json'),'elapsed_s':g['elapsed_s'],'peak_tree_rss_bytes':g['peak_tree_rss_bytes']}
def link_worker(args):
    from pcc.backend.owned_elf_link import link_inputs
    manifest,archive,out,mapping,expected=args;need(sha(archive)==expected,'link archive identity');link_inputs(target=TARGET,output=out,manifest=manifest,archives=[archive],expected_archive_identity=(archive,expected),function_map_path=mapping)
def launch_worker(args):
    image,manifest,raw=args;need(not os.path.lexists(raw),'raw destination exists');
    try:os.fstat(91);raise ValueError('FD91 already in use')
    except OSError:pass
    fd=os.open(raw,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    if fd!=91:os.dup2(fd,91,inheritable=True);os.close(fd)
    else:os.set_inheritable(fd,True)
    os.execve(image,[image,'--pcc-python-multi-codegen-worker',manifest],dict(os.environ,PCC_PERF_ALLOC_WHOLE_FD='91:class_gen'))
def run(root):
    import alloc_census_decode,alloc_census_runtime
    from pcc.driver.bootstrap_cache_identity import bootstrap_source_sha256
    from scripts import pcc_worker_cpu_pc_report as worker_report
    lease=bundle.workflow_lease();image,archive,directory,manifest,row,binding=admit(root,lease);need(shutil.disk_usage(directory).free>2*GIB,'insufficient diagnostic disk reserve')
    work=directory/'alloc-census-work';work.mkdir(exist_ok=False);steps=[];env=env_for(root,archive);script=Path(__file__).resolve()
    control=work/'control-relink';steps.append(guard(root,work,'baseline-link',[sys.executable,'-B',script,'--link',manifest,archive,control,'',sha(archive)],env,180,4*GIB));need(sha(control)==row['image_sha256']==sha(image),'baseline relink differs');control.unlink()
    source_files=verify._Files();identity,files=verify._source_files(root,source_files);need(identity==row['source'],'diagnostic clean source differs');overlay=work/'source-overlay';overlay.mkdir()
    for rel,digest in files.items():
        src=root/rel;raw=src.read_bytes();need(hashlib.sha256(raw).hexdigest()==digest,'source changed');dest=overlay/rel;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(overlay_source(rel,raw)if rel in OWNERS else raw)
    helper=work/'whole-helper.o';exporter=work/'whole-export.o'
    for name,out in [('alloc_census_whole',helper),('alloc_census_whole_export',exporter)]:steps.append(guard(root,work,name,[image,'--backend','self','--emit-obj',out,script.parent/(name+'.c')],c_helper_env(root,archive),90,1536*1024**2))
    runtime_out=work/'runtime';oe=env_for(overlay,archive);steps.append(guard(root,work,'runtime-build',[sys.executable,'-B',script.parent/'alloc_census_runtime.py',root,overlay,archive,runtime_out,helper,exporter],oe,180,1536*1024**2));dr=runtime_out/'diagnostic-runtime.a';dr_receipt=json.loads((runtime_out/'receipt.json').read_text());need(sha(dr)==dr_receipt['diagnostic_archive_sha256'],'diagnostic archive output')
    diag=work/'pcc1-diagnostic';mapping=work/'pcc1-diagnostic.functions.jsonl';steps.append(guard(root,work,'diagnostic-link',[sys.executable,'-B',script,'--link',manifest,dr,diag,mapping,sha(dr)],env,180,4*GIB))
    context=work/'context';steps.append(guard(root,work,'context-capture',[sys.executable,'-B','-P',root/'scripts/replay_pcc_codegen_worker.py','--capture-context','--host-source-root',root,'--entry',root/'pcc/__main__.py','--module',MODULE,'--output-dir',context,'--jobs','2'],env,180,1536*1024**2));c=json.loads((context/'capture.json').read_text());need(c['codegen_workers_executed']==0 and c['host_source_root']==str(root)and c['source_sha256']==bootstrap_source_sha256(root),'capture context identity');item,=[x for x in c['manifests']if x['module']==MODULE];index=item['index'];old=Path(item['manifest']);oldbytes=old.read_bytes();need(sha(old)==item['sha256'],'context manifest identity');names=worker_report._manifest(oldbytes,index,MODULE);need(sha(names['ast'])==item['ast_sha256'] and sha(names['exports'])==c['exports_sha256'],'frozen context identity')
    artifacts=[];raw_out=work/'allocation.raw'
    for mode,compiler in [('control',image),('diagnostic',diag)]:
        arm=work/('arm-'+mode);arm.mkdir();art=arm/'artifacts';art.mkdir();m=arm/'worker.manifest';lines=oldbytes.decode().splitlines();lines[1]=str(arm/'result.tsv');lines[2]=str(art);m.write_text('\n'.join(lines)+'\n');worker_report._manifest(m.read_bytes(),index,MODULE);before=sha(m)
        args=[compiler,'--pcc-python-multi-codegen-worker',m]if mode=='control'else[sys.executable,'-B',script,'--launch',compiler,m,raw_out]
        steps.append(guard(root,work,'native-'+mode,args,env,600,1536*1024**2));result=(arm/'result.tsv').read_text().splitlines();need(len(result)==1,'worker terminal count');fields=result[0].split('\t');p=art/f'module_{index}.direct.pidx';need(len(fields)==12 and fields[:5]==['OK',str(index),MODULE,'0','0']and fields[-2:]==['PIDX',str(p)]and sha(m)==before,'worker terminal PIDX identity');artifacts.append({'mode':mode,'pidx_sha256':sha(p),'pidx_bytes':p.stat().st_size,'manifest_sha256':before})
    need(artifacts[0]['pidx_sha256']==artifacts[1]['pidx_sha256']and artifacts[0]['pidx_bytes']==artifacts[1]['pidx_bytes'],'diagnostic output differs');source_files.verify();need(sha(image)==row['image_sha256']and sha(archive)==row['archive_sha256']and sha(old)==item['sha256']and sha(names['ast'])==item['ast_sha256']and sha(names['exports'])==c['exports_sha256'],'diagnostic input changed')
    report=alloc_census_decode.parse(raw_out,diag,mapping);export=root/'build/stage1-alloc-census-export';export.mkdir(exist_ok=False);shutil.copyfile(raw_out,export/'allocation.raw');write(export/'report.json',report);write(export/'receipt.json',{'status':'PASS','scope':'whole frontend-only native worker process-start to successful-main-return, no timing or full Stage2 claim','producer':lease,'source':identity,'original_image_sha256':row['image_sha256'],'diagnostic_image_sha256':sha(diag),'diagnostic_map_sha256':sha(mapping),'runtime':dr_receipt,'steps':steps,'worker_arms':artifacts,'export_sha256':sha(raw_out)});print('actual native whole allocation census complete')
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--link':link_worker(sys.argv[2:])
    elif len(sys.argv)>1 and sys.argv[1]=='--launch':launch_worker(sys.argv[2:])
    else:
        try:run(ROOT)
        except Exception as exc:
            out=ROOT/'build/stage1-alloc-census-export';out.mkdir(parents=True,exist_ok=True)
            if not (out/'receipt.json').exists():write(out/'receipt.json',{'status':'HOLD','scope':'diagnostic only, normal CI untouched','reason':str(exc)[:1000]})
            raise
