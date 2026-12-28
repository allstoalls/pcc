"""Build a diagnostic-only sibling archive from verified original runtime inputs."""
from __future__ import annotations
import hashlib,json,os,re,sys
from pathlib import Path
from alloc_census_sources import OWNERS,blob,overlay_source
SELECTED=('py_obj','py_class_create','py_tuple','py_str','freestanding_allocator','freestanding_c_linux_start')
TARGET='x86_64-unknown-linux-gnu'
def need(ok,msg):
    if not ok:raise ValueError(msg)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def normalize_path(raw,old_path,new_path):
    old=str(old_path).encode();new=str(new_path).encode();e=lambda x:b''.join(('\\%02X'%v).encode()for v in x)
    if e(old) not in raw:return raw
    names=[l.split(b' ')[0] for l in raw.splitlines() if e(old) in l]
    need(len(names)==2 and any(n.startswith(b'@.tb.file.')for n in names) and any(n.startswith(b'@.pystr.obj.')for n in names),'diagnostic path declarations differ')
    lines=[];pylen=0
    for line in raw.splitlines(keepends=True):
        if any(re.search(re.escape(n)+rb'(?![\w.])',line)for n in names):
            line=line.replace(('[%d x i8]'%(len(old)+1)).encode(),('[%d x i8]'%(len(new)+1)).encode()).replace(e(old),e(new))
            if line.startswith(b'@.pystr.obj.')and e(new) in line:
                a=('i64 %d, i64 -1, i64 -1,'%len(old)).encode();b=('i64 %d, i64 -1, i64 -1,'%len(new)).encode();need(line.count(a)==1,'diagnostic pystr extent');line=line.replace(a,b);pylen+=1
        lines.append(line)
    need(pylen==1,'diagnostic pystr adjustment');return b''.join(lines)
def start_overlay(raw,recorded_sha):
    need(sha(raw)==recorded_sha,'original _start IR identity')
    text=raw.decode('utf8');a=text.index('define external void @_start(');b=text.index('\n}\n',a);fn=text[a:b+1];lines=fn.splitlines(keepends=True);hits=[i for i,l in enumerate(lines)if ' = call i64 ' in l and '@pcc_process_call_main(' in l];need(len(hits)==1,'unique main call in _start');i=hits[0];previous=lines[i-1].strip();need(previous.endswith(':'),'main call block');block=previous[:-1];ssa=lines[i].strip().split(' = ',1)[0];tail=''.join(lines[i+1:i+4]);m=re.fullmatch(r'  (%[^ ]+) = trunc i64 '+re.escape(ssa)+r' to i32\n  call void \(i32\) @exit\(i32 \1\)\n  br label %[^\n]+\n',tail);need(m is not None,'exact main exit tail')
    new='  %pcc.perf.whole.status.zero = icmp eq i64 '+ssa+', 0\n  br i1 %pcc.perf.whole.status.zero, label %pcc.perf.whole.finish, label %pcc.perf.whole.exit\n\npcc.perf.whole.finish:\n  call void () @pcc_perf_alloc_whole_finish()\n  br label %pcc.perf.whole.exit\n\npcc.perf.whole.exit:\n'+tail
    phi='['+ssa+', %'+block+']';phi_new='['+ssa+', %pcc.perf.whole.exit]';decl='declare external void @exit(i32)\n';decl_new=decl+'declare external void @pcc_perf_alloc_whole_finish()\n';need(text.count(tail)==text.count(phi)==text.count(decl)==1 and 'pcc.perf.whole.' not in text,'unique diagnostic anchors');out=text.replace(tail,new).replace(phi,phi_new).replace(decl,decl_new);need(out.replace(new,tail).replace(phi_new,phi).replace(decl_new,decl)==text,'reversible diagnostic overlay');return out.encode('utf8')
def allocator_overlay(raw,recorded_sha):
    need(sha(raw)==recorded_sha,'original allocator IR identity')
    text=raw.decode('utf8')
    header='define external ptr @pcc_allocator_alloc_object(i64 %size) "no-builtins" {'
    symbol='@pcc_perf_alloc_route_note_pointer'
    need(text.count(header)==1 and symbol not in text,'unique allocator diagnostic anchors')
    a=text.index(header); z=text.index('\n}\n',a)+3
    fn=text[a:z]
    returns=re.findall(r'^  ret ptr (null|%[\w.]+)\n',fn,re.M)
    direct=re.findall(r'^  (%[\w.]+) = call ptr \(i64, i64\) @pcc_allocator_allocate_raw\(i64 %size, i64 16\)\n',fn,re.M)
    need(len(direct)==1 and returns.count(direct[0])==1,'allocator direct return origin')
    small=[v for v in returns if v!='null' and v!=direct[0]]
    need(len(small)==1,'allocator small pointer origin')
    if len(returns)==4 and returns.count('null')==2:
        need(len(re.findall(r'^  '+re.escape(small[0])+r' = phi ptr ',fn,re.M))==1,'allocator small pointer origin')
    elif len(returns)==3 and returns.count('null')==1:
        # Cold outlining moves the former small result phi and failure into
        # a private two-argument helper. Count the caller return once, not
        # the helper's internal returns (which may also yield NULL).
        slow=re.findall(r'^  '+re.escape(small[0])+r' = call ptr \(i64, i64\) @pcc_allocator_alloc_object\.slow\.0\(i64 %size, i64 (%[\w.]+)\)\n',fn,re.M)
        need(len(slow)==1 and len(re.findall(r'^  '+re.escape(slow[0])+r' = phi i64 ',fn,re.M))==1,'allocator outlined small pointer origin')
        need(len(re.findall(r'^define internal ptr @pcc_allocator_alloc_object\.slow\.0\(i64 %size, i64 %[\w.]+\) noinline "no-builtins" \{',text,re.M))==1,'allocator outlined helper identity')
    else:
        raise ValueError('allocator return topology')
    added=[]
    def instrument(m):
        call='  call void (i64, ptr) '+symbol+'(i64 %size, ptr '+m[1]+')\n'
        added.append(call)
        return call+m[0]
    edited=re.sub(r'^  ret ptr (null|%[\w.]+)\n',instrument,fn,flags=re.M)
    decl='declare external void '+symbol+'(i64, ptr)\n'
    first=text.index('define ')
    need(first<=a,'allocator declaration insertion')
    out=text[:first]+decl+text[first:a]+edited+text[z:]
    undo=out.replace(decl,'',1)
    for call in added:undo=undo.replace(call,'',1)
    need(undo==text,'reversible allocator diagnostic overlay')
    return out.encode('utf8')
def build(original_root,overlay,archive,out,helper,exporter):
    from pcc.backend.elf_x86_64 import read_archive_payloads,parse_relocatable,STB_GLOBAL,STB_WEAK,SHN_UNDEF
    from pcc.backend.ar_writer import write_archive
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.self_backend_parse import parse_self_backend_module
    from pcc.backend.self_backend_verify import verify_parsed_module
    from pcc.frontends.python.owned_runtime_build import _build_runtime_module,runtime_ir_passes,runtime_image_local_globals,cross_module_inline_target
    original_root,overlay,archive,out,helper,exporter=map(Path,(original_root,overlay,archive,out,helper,exporter));out.mkdir(exist_ok=False)
    manifest=json.loads(Path(str(archive)+'.provenance.json').read_text());need(manifest['target_triple']==TARGET,'x64 diagnostic only')
    # Selective object replacement cannot account for uninstrumented copies
    # of allocation bodies in other, cross-module-inlined archive members.
    need(not cross_module_inline_target(TARGET),'diagnostic sibling does not yet support cross-module inlined runtime archives')
    records=manifest['members'];payloads=read_archive_payloads(archive.read_bytes());need(len(records)==len(payloads),'runtime member identity')
    context=Path(str(archive)+'.objects');image_local=set();original_ir={};members={}
    for (name,payload),record in zip(payloads,records,strict=True):
        need(name==record['member'] and sha(payload)==record['object_sha256'] and record['runtime_build_config']=={'threads':True,'refcount':'atomic'},'runtime member identity '+name)
        ir=(context/(name[:-2]+'.ll')).read_bytes();need(sha(ir)==record['ir_sha256'] and (context/name).read_bytes()==payload,'original runtime IR/object context '+name)
        image_local.update(runtime_image_local_globals([ir.decode('utf8')]))
        members[name]=record
        if name[:-2] in SELECTED:original_ir[name[:-2]]=ir
    need(set((context/'image-local-globals.txt').read_text().splitlines())==image_local,'original image-local context')
    observed={}
    for rel in OWNERS:
        raw=(original_root/rel).read_bytes();need((overlay/rel).read_bytes()==overlay_source(rel,raw),'runtime diagnostic source '+rel);observed[rel]=blob(raw)
    config={'threads':True,'refcount':'atomic'};runtime=overlay/'pcc/runtime';passes=runtime_ir_passes(str(runtime));replaced={}
    for name in SELECTED:
        if name=='freestanding_c_linux_start':ir=start_overlay(original_ir[name],members[name+'.o']['ir_sha256'])
        elif name=='freestanding_allocator':ir=allocator_overlay(original_ir[name],members[name+'.o']['ir_sha256'])
        else:
            _build_runtime_module(str(runtime),name,TARGET,str(out),passes,config,phase='ir')
            _build_runtime_module(str(runtime),name,TARGET,str(out),passes,config,phase='object',image_local_globals=frozenset(image_local))
            ir=normalize_path((out/(name+'.ll')).read_bytes(),runtime/'py'/(name+'.py'),original_root/'pcc/runtime/py'/(name+'.py'))
        verify_parsed_module(parse_self_backend_module(ir.decode('utf8')));data=emit_owned_object(ir.decode('utf8'),TARGET)
        def defs(p):return {s.name:(s.type,s.binding)for s in parse_relocatable(p).symbols if s.name and s.binding in (STB_GLOBAL,STB_WEAK)and s.section_index!=SHN_UNDEF}
        old=next(p for n,p in payloads if n==name+'.o');need(defs(old)==defs(data),'diagnostic public symbols differ '+name)
        (out/(name+'.diagnostic.ll')).write_bytes(ir);(out/(name+'.diagnostic.o')).write_bytes(data);replaced[name+'.o']=data
    a=helper.read_bytes();b=exporter.read_bytes();ordered=[(n,replaced.get(n,p))for n,p in payloads]+[('pcc_perf_alloc_whole.o',a),('pcc_perf_alloc_whole_export.o',b)];data=write_archive(ordered);need(read_archive_payloads(data)==ordered,'diagnostic archive bytes');(out/'diagnostic-runtime.a').write_bytes(data)
    (out/'receipt.json').write_text(json.dumps({'scope':'DIAGNOSTIC_ONLY_NOT_PRODUCTION','observed_source_blobs':observed,'original_archive_sha256':sha(archive.read_bytes()),'diagnostic_archive_sha256':sha(data),'unchanged_members':len(payloads)-len(replaced),'changed_members':{n:sha(p)for n,p in replaced.items()},'helper_sha256':sha(a),'exporter_sha256':sha(b)},indent=2)+'\n')
if __name__=='__main__':build(*sys.argv[1:])
