"""Strict host decoder for whole-only diagnostic export and exact sibling PC map."""
import bisect,hashlib,json,struct,sys,stat
from pathlib import Path
DENSE=65536;SPARSE=2048;SITE=8192;SNAP=32+DENSE*40+SPARSE*48;ARITY=66;STRING_BYTES=2*SITE*24;MASK=(1<<32)-1
MAGIC=0x314c4f48454c4f57;TERM=0x3154454c504d4f43
ROUTE_BYTES=2160;OWNED_ROOT_BYTES=SITE*48;ROUTE_CLASSES=(16,32,48,64,80,128,256,512,1024,2048,4096,8192,16384);ROUTE_NAMES=('managed32','legacy48','raw_slab_fallback','direct_mapping');LIMIT=(1<<63)-1
sha=lambda b:hashlib.sha256(b).hexdigest()
def require(x,msg):
    if not x:raise ValueError(msg)
def read(p,cap):
    p=Path(p);s=p.lstat();require(stat.S_ISREG(s.st_mode)and 0<s.st_size<=cap,'bounded regular file');d=p.read_bytes();require(len(d)==s.st_size,'size change');return d

def map_sites(image_path,map_path,sites,string_planes=None,owned_root_sites=None):
    image=read(image_path,1024*1024*1024);lines=read(map_path,128*1024*1024).splitlines();head=json.loads(lines[0]);require(head['schema']=='pcc.owned-elf-function-map.v1' and head['image_sha256']==sha(image) and head['image_bytes']==len(image),'map/image identity');rows=[json.loads(x)for x in lines[1:]];require(len(rows)==head['function_count'],'function count');starts=[x['start']for x in rows];require(all(x['start']<x['end'] and 0<=x['file_offset']<=len(image)-(x['end']-x['start']) for x in rows),'ranges');require(all(rows[i-1]['end']<=rows[i]['start']for i in range(1,len(rows))),'sorted nonoverlap')
    def target(name):
        found=[x for x in rows if x['name']==name];require(len(found)==1,'exact target symbol '+name);return found[0]['start']
    def owner(pc,dest):
        i=bisect.bisect_right(starts,pc-5)-1
        if i>=0:
            r=rows[i]
            if r['start']<=pc-5 and pc-1<r['end']:
                off=r['file_offset']+(pc-5-r['start']);code=image[off:off+5]
                if len(code)==5 and code[0]==0xE8 and pc+struct.unpack('<i',code[1:])[0]==dest:return r['name']
        return 'UNKNOWN'
    dest=target('py_tuple_new');resolved=[]
    for pc,n,fail,sum_n,nbytes,n2 in sites:
        resolved.append(dict(return_pc=pc,caller=owner(pc,dest),success=n,failure=fail,sum_arity=sum_n,requested_bytes=nbytes,arity2=n2))
    strings=[]
    if string_planes is not None:
        for name,plane in zip(('pcc_gc_alloc','py_str_new'),string_planes,strict=True):
            dest=target(name);strings.append([dict(return_pc=pc,caller=owner(pc,dest),success=n,requested_bytes=b) for pc,n,b in plane])
    parents=[]
    if owned_root_sites:
        dest=target('py_tuple_from_owned_roots')
        for pc,n,fail,sum_n,nbytes,n2 in owned_root_sites:
            parents.append(dict(return_pc=pc,caller=owner(pc,dest),success=n,failure=fail,sum_arity=sum_n,requested_bytes=nbytes,arity2=n2))
    return resolved,head,strings,parents

def decode_routes(plane,managed_n,managed_bytes):
    require(len(plane)==ROUTE_BYTES,'route plane extent')
    rows=[];count=0;requested=0;p=0;class128=[]
    for route in range(4):
        for lane in range(14):
            n,b,u,physical=struct.unpack_from('<4Q',plane,p);p+=32
            require(max(n,b,u,physical)<=LIMIT,'route overflow')
            if route<3 and lane==5:class128.append((n,b))
            if not n:require(not (b or u or physical),'empty route row');continue
            require((route==3)==(lane==13) and b<=u<=physical,'route origin/lane')
            if route==3:
                require(b>=16385*n and physical-u==48*n and physical%4096==0 and 63*n<=physical-b<=4158*n,'route direct geometry')
                actual=None
            else:
                current=ROUTE_CLASSES[lane];lo=ROUTE_CLASSES[lane-1]+1 if lane else 16
                require(lo*n<=b<=current*n,'route requested range')
                actual=({48:64,80:128}.get(current,current) if route==2 else current)
                prefix=32 if route==0 else 48
                require(u==actual*n and physical==(actual+prefix)*n,'route slab geometry')
            count+=n;requested+=b
            require(count<=LIMIT and requested<=LIMIT,'route total overflow')
            rows.append(dict(origin=ROUTE_NAMES[route],requested_class=ROUTE_CLASSES[lane] if lane<13 else None,actual_usable_class=actual,allocator_success=n,requested_bytes=b,usable_bytes=u,cumulative_physical_bytes=physical,physical_unit='direct_mapping' if route==3 else 'slab_cell'))
    for lane in range(14):
        n,b=struct.unpack_from('<2Q',plane,p);p+=16
        require(not (n or b),'allocator return failure')
    subbins=[]
    for route in range(3):
        sn=sb=0
        for lo,hi in ((81,96),(97,112),(113,128)):
            n,b=struct.unpack_from('<2Q',plane,p);p+=16
            require(max(n,b)<=LIMIT and lo*n<=b<=hi*n,'route class128 subbin')
            sn+=n;sb+=b
            require(sn<=LIMIT and sb<=LIMIT,'route subbin overflow')
            subbins.append(dict(origin=ROUTE_NAMES[route],requested_min=lo,requested_max=hi,allocator_success=n,requested_bytes=b))
        require((sn,sb)==class128[route],'route class128 reconciliation')
    require(p==len(plane) and (count,requested)==(managed_n,managed_bytes),'allocator/managed reconciliation')
    return dict(scope='successful physical allocator returns; cumulative cell/mapping bytes, not resident or peak',allocator_success=count,allocator_requested_bytes=requested,allocator_failures=0,managed_success=managed_n,managed_requested_bytes=managed_bytes,rows=rows,class128_subbins=subbins)

def parse(path,image,map_path):
    data=read(path,16*1024*1024);require(len(data)>=136,'truncated');h=struct.unpack_from('<16Q',data);require(h[0]==MAGIC and h[1] in (1,2,3,4) and h[2:5]==(1,SNAP,DENSE*8) and h[6:8]==(SITE*48,ARITY) and h[14]==(STRING_BYTES if h[1]>=2 else 0) and h[15]==(ROUTE_BYTES+OWNED_ROOT_BYTES if h[1]==4 else ROUTE_BYTES if h[1]==3 else 0),'header');name_n=h[5];require(name_n<=1048576,'name cap');expected=128+SNAP+2*DENSE*8+name_n+SITE*48+2*ARITY*8 +h[14]+h[15]+8;require(len(data)==expected and struct.unpack_from('<Q',data,len(data)-8)[0]==TERM,'terminal or size');p=128;ident,r0,r1,error=struct.unpack_from('<4Q',data,p);p+=32;require(ident==0 and error==0,'snapshot invalid');tags={}
    def check(tag,values):
        a,b,c,d,e=values;require(e==0 and a==c and d<=b,'row invalid');
        if a or b or c or d:require(tag not in tags,'duplicate tag');tags[tag]=dict(success=c,bytes=d,requested=b)
    for tag in range(DENSE):check(tag,struct.unpack_from('<5Q',data,p));p+=40
    for i in range(SPARSE):
        key,*v=struct.unpack_from('<6Q',data,p);p+=48
        if not key:require(not any(v),'empty sparse value');continue
        require(1<=key<=1<<32,'sparse key');tag=(key-1)&MASK;tag=tag-(1<<32)if tag>=1<<31 else tag;require(tag<0 or tag>=DENSE,'sparse overlaps dense');check(tag,v)
    require(sum(x['success']for x in tags.values())==h[8]and sum(x['bytes']for x in tags.values())==h[9],'totals');off=struct.unpack_from('<'+str(DENSE)+'Q',data,p);p+=DENSE*8;lens=struct.unpack_from('<'+str(DENSE)+'Q',data,p);p+=DENSE*8;name_data=data[p:p+name_n];p+=name_n;labels={}
    for tag,(o,n) in enumerate(zip(off,lens,strict=True)):
        if not o:require(n==0,'missing name offset');continue
        require(104<=tag<DENSE and tag!=200 and o<=name_n and n<1024 and n<name_n-(o-1) and name_data[o-1+n]==0,'name extent');labels[tag]=name_data[o-1:o-1+n].decode('utf8','backslashreplace')
    sites=[];seen=set()
    for i in range(SITE):
        pc,n,fail,sum_n,b,n2=struct.unpack_from('<6Q',data,p);p+=48
        if not pc:require(not (n or fail or sum_n or b or n2),'empty site');continue
        require(pc not in seen and fail==0 and b==n*24+sum_n*8 and n2<=n,'site invalid');seen.add(pc);sites.append((pc,n,fail,sum_n,b,n2))
    arity=struct.unpack_from('<66Q',data,p);p+=66*8;failed=struct.unpack_from('<66Q',data,p);p+=66*8;require(not any(failed)and sum(arity)==sum(x[1]for x in sites)==h[10]and sum(x[4]for x in sites)==h[11],'canonical tuple totals');require(tags.get(7,{}).get('success',0)-h[10]==h[12]and tags.get(7,{}).get('bytes',0)-h[11]==h[13],'tag7 residual');
    string_planes=None
    if h[1]>=2:
        string_planes=[];string_totals=[]
        for kind in range(2):
            plane=[];seen=set()
            for i in range(SITE):
                pc,n,b=struct.unpack_from('<3Q',data,p);p+=24
                if not pc:require(not (n or b),'empty string site');continue
                require(pc not in seen and n>0 and b>=41*n,'string site invalid');seen.add(pc);plane.append((pc,n,b))
            string_planes.append(plane);string_totals.append((sum(x[1] for x in plane),sum(x[2] for x in plane)))
        total=tags.get(4,{});require(string_totals[0]==(total.get('success',0),total.get('bytes',0)),'string allocator total');require(all(a<=b for a,b in zip(string_totals[1],string_totals[0],strict=True)),'canonical string residual');residual_n=string_totals[0][0]-string_totals[1][0];residual_bytes=string_totals[0][1]-string_totals[1][1];require(residual_bytes>=41*residual_n and (residual_n or not residual_bytes),'canonical string residual geometry')
    allocator_routes=None
    if h[1]>=3:
        allocator_routes=decode_routes(data[p:p+ROUTE_BYTES],h[8],h[9]);p+=ROUTE_BYTES
    owned_root_sites=None
    if h[1]==4:
        owned_root_sites=[];seen=set()
        for i in range(SITE):
            pc,n,fail,sum_n,b,n2=struct.unpack_from('<6Q',data,p);p+=48
            if not pc:require(not (n or fail or sum_n or b or n2),'empty owned-root site');continue
            require(pc not in seen and n>0 and fail==0 and n<=sum_n<=n*134217728 and b==n*24+sum_n*8 and n2<=n and max(n,sum_n,b,n2)<=LIMIT,'owned-root site invalid')
            seen.add(pc);owned_root_sites.append((pc,n,fail,sum_n,b,n2))
    require(p+8==len(data),'size drift');resolved,head,strings,parents=map_sites(image,map_path,sites,string_planes,owned_root_sites)
    if owned_root_sites is not None:
        direct=[row for row in resolved if row['caller']=='py_tuple_from_owned_roots']
        fields=('success','failure','sum_arity','requested_bytes','arity2')
        require(tuple(sum(row[k] for row in direct) for k in fields)==tuple(sum(row[k] for row in parents) for k in fields),'owned-root parent/direct reconciliation')
    report=dict(scope='whole diagnostic process-start to successful main return; caller direct E8 or UNKNOWN',export_sha256=sha(data),image_sha256=head['image_sha256'],tags=tags,class_labels=labels,total_success=h[8],total_bytes=h[9],canonical_tuple_success=h[10],canonical_tuple_bytes=h[11],tag7_residual_success=h[12],tag7_residual_bytes=h[13],arity=arity,sites=sorted(resolved,key=lambda x:-x['success']),rejected=[r0,r1],terminal_pair_available=False)
    if string_planes is not None:
        report['string_origins']={'allocated':sorted(strings[0],key=lambda x:-x['success']),'canonical_str_new':sorted(strings[1],key=lambda x:-x['success']),'canonical_success':string_totals[1][0],'canonical_bytes':string_totals[1][1],'residual_success':string_totals[0][0]-string_totals[1][0],'residual_bytes':string_totals[0][1]-string_totals[1][1]}
    if allocator_routes is not None:report['allocator_routes']=allocator_routes
    if owned_root_sites is not None:
        report['owned_root_tuple_parents']={'scope':'refined subset of canonical tuple counts, not additive; direct E8 or UNKNOWN', 'sites':sorted(parents,key=lambda x:-x['success']), 'success':sum(x['success'] for x in parents), 'requested_bytes':sum(x['requested_bytes'] for x in parents)}

    return report
if __name__=='__main__':print(json.dumps(parse(*sys.argv[1:]),indent=2))
