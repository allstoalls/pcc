"""Raw memory and managed-object operations for running runtime bodies in Python.

The model supplies the ABI below the runtime's own functions, whose bodies run
unchanged. Native execution is a separate qualification.
"""
from __future__ import annotations

import ast
import os
from pathlib import Path
import weakref

from pcc.runtime.py import py_abi_constants as abi

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'pcc/runtime/py/py_file_open.py'
PLATFORM = ROOT / 'pcc/runtime/py/freestanding_platform_fs.py'


class Memory:
    def __init__(self, size=0):
        self.data = bytearray(size)
        self.cells = {}
        self.freed = False


class Ptr:
    def __init__(self, memory, offset=0):
        self.memory, self.offset = memory, offset


class Obj:
    def __init__(self, kind, value=None):
        self.kind, self.value = kind, value
        self.flags, self.pins, self.attrs = 0, 0, {}
        self.methods = {}


class Runtime:
    def __init__(self):
        self.globals = {}
        self.exports = {}
        self.handles = {}
        self.frames = []
        self.error = None
        self.exits = []
        self.memory = []
        self.fail_state = False
        self.fail_setattr = False
        self.leases = {}
        self.none = Obj('none')
        self.true, self.false = Obj('bool', True), Obj('bool', False)
        self.globals.update(py_None=self.none, py_True=self.true, py_False=self.false)
        ns = {name: getattr(abi, name) for name in dir(abi) if name.isupper()}
        ns.update({
            'c_ptr': object, 'i64': int, 'null': lambda: None,
            'ptr_is_null': lambda x: int(x is None), 'ptr_eq': lambda a,b: int(a is b),
            'is_tagged_int': lambda x: isinstance(x,int),
            'ptr_add': lambda p,n: Ptr(p.memory,p.offset+n),
            'malloc': self.alloc, 'stack_alloc': self.alloc, 'free': self.free,
            'memcpy': self.memcpy, 'memset': self.memset, 'cstr': self.cstr,
            'strlen': lambda p: len(self.raw(p)),
            'load_ptr': self.read, 'store_ptr': self.write,
            'load_i32': self.read, 'load_i64': self.read,
            'store_i32': self.write, 'store_i64': self.write,
            'load_i8': self.byte, 'store_i8': self.store_byte,
            'global_load_ptr': self.global_load,
            'global_store_ptr': self.global_store,
            'global_addr': self.global_addr,
            'define_global_i32': lambda k,v:self.define(k,v),
            'define_global_i64': lambda k,v:self.define(k,v),
            'define_global_ptr_null': lambda k:self.globals.setdefault(k,None),
            'define_global_null_ptr_array': lambda k,n:self.globals.setdefault('address:'+k,self.alloc(8*n)),
            'atomic_load_i64': lambda p,n,*_: self.read(p,n),
            'atomic_cas_i64': self.cas, 'atomic_rmw_i64': self.rmw,
            'atomic_rmw_i32': self.rmw,
            'int_to_ptr': lambda n: n, 'ptr_to_int': lambda p:p,
            'target_sys_platform': lambda:self.cstr('linux'),
            'function_addr':lambda name:self.exports[name],
            'pcc_mutex_new': lambda:self.alloc(8), 'pcc_mutex_free': self.free,
            'pcc_mutex_lock': lambda p:0, 'pcc_mutex_unlock':lambda p:0,
            'pcc_gc_pin': self.pin, 'pcc_gc_unpin': self.unpin,
            'pcc_gc_frame_enter': lambda m,s:self.frames.append(s),
            'pcc_gc_frame_leave': lambda s:self.frames.remove(s),
            'pcc_gc_store_root': lambda s,v:self.write(s,0,v),
            'pcc_gc_take_pinned_slot': self.take,
            'pcc_gc_take_slot': self.take_slot,
            'pcc_gc_note_write_barrier': lambda *args:None,
            'pcc_gc_load_ptr': lambda owner,p:self.read(p,0),
            'pcc_py_gc_minor_graph_lock':lambda:None,
            'pcc_py_gc_minor_graph_unlock':lambda:None,
            'pcc_gc_scheduler_root_register_handle': self.register,
            'pcc_gc_scheduler_root_unregister_handle': lambda h:self.handles.pop(h),
            'pcc_gc_root_copy_lease':self.copy_lease,
            'pcc_gc_root_copy':self.root_copy,
            'pcc_gc_foreign_lease_release':self.release_lease,
            'py_incref':lambda x:None, 'py_decref':lambda x:None,
            'py_err_occurred':lambda:int(self.error is not None),
            'py_exc_new':lambda tag,msg:Obj('exception',(tag,self.raw(msg).decode())),
            'py_raise_owned':lambda exc:setattr(self,'error',exc),
            'py_clear_exception':lambda:setattr(self,'error',None),
            'py_tls_exc_swap_slot':self.swap_error,
            'py_str_new':lambda p,n:Obj('str',self.raw_count(p,n).decode()),
            'py_str_utf8':lambda o:self.cstr(o.value),
            # No model object is an instance of a str or bytes subclass.
            'py_str_payload':lambda o:o if isinstance(o,Obj) and o.kind=='str' else None,
            'py_bytes_payload':lambda o:o if isinstance(o,Obj) and o.kind=='bytes' else None,
            'py_obj_type_name':lambda o:Obj('str','int' if isinstance(o,int) else
                                            'NoneType' if o is None else o.kind),
            'py_str_concat':lambda a,b:Obj('str',a.value+b.value),
            'py_obj_repr':lambda o:Obj('str',repr(o.value)),
            'py_obj_truthy':lambda o:int(bool(o.value)),
            'py_int_from_i64':lambda n:n, 'py_int_value_i64':lambda n:n,
            'py_list_new':self.new_list, 'py_list_get':self.list_get,
            'py_list_len':lambda o:len(o.value),
            'py_list_set':self.list_set, 'py_list_append':self.list_append,
            'py_list_setitem':self.list_setitem,
            'py_tuple_new':lambda n:Obj('tuple',[None]*n),
            'py_tuple_get':lambda o,i:o.value[i],
            'py_tuple_len':lambda o:len(o.value),
            'py_tuple_set_item':lambda o,i,v:o.value.__setitem__(i,v),
            'py_obj_getattr':self.getattr,
            'py_obj_call':self.call,
            'py_obj_setattr':self.setattr,
            'py_class_new':lambda *args:Obj('class'),
            'py_class_setattr':self.setattr,
            'py_class_add_method':lambda cls,name,func:cls.methods.__setitem__(self.raw(name).decode(),func),
            'py_func_new_named':lambda entry,cap,name:Obj('func',(entry,cap)),
            'py_weakref_new':self.new_weakref,
            'py_os_path_abspath':lambda o:Obj('str',os.path.abspath(o.value)),
            'py_os_path_exists':lambda o:int(os.path.exists(o.value)),
            'getenv':lambda name:None,
            'atexit':lambda callback:self.exits.append(callback) or 0,
            'errno_message':self.errno_message,
            'access':self.access, 'getpid':lambda:123,
            'mkdir':self.mkdir, 'stat_kind':self.stat_kind,
            'readlink':self.readlink, 'unlinkat':self.unlinkat,
            'directory_open':self.directory_open,
            'directory_next':self.directory_next, 'directory_error':lambda s:0,
            'directory_close':lambda s:None, 'chmod_file':self.chmod,
            'logical_shift_right_i64':lambda n,b:(n&((1<<64)-1))>>b,
        })
        self.ns=ns
        self.load(PLATFORM)
        self.load(SOURCE)

    def load(self,path):
        tree=ast.parse(path.read_text())
        kept=[]
        exports={}
        for node in tree.body:
            if isinstance(node,ast.FunctionDef):
                for decorator in node.decorator_list:
                    if (isinstance(decorator,ast.Call) and isinstance(decorator.func,ast.Name)
                            and decorator.func.id=='c_abi_export'):
                        exports[decorator.args[0].value]=node.name
                node.decorator_list=[]; kept.append(node)
            elif isinstance(node,ast.Assign) and isinstance(node.value,ast.Constant):
                kept.append(node)
            elif isinstance(node,ast.Expr) and isinstance(node.value,ast.Call) and isinstance(node.value.func,ast.Name) and node.value.func.id.startswith('define_global_'):
                kept.append(node)
        exec(compile(ast.Module(kept,type_ignores=[]),str(path),'exec'),self.ns)
        self.exports.update({symbol:self.ns[name] for symbol,name in exports.items()})

    def alloc(self,n):
        m=Memory(n);self.memory.append(m);return Ptr(m)
    def free(self,p):
        if p is not None:
            assert not p.memory.freed; p.memory.freed=True;p.memory.cells.clear()
    def cstr(self,s):
        p=self.alloc(len(s.encode())+1);p.memory.data[:]=s.encode()+b'\0';return p
    def raw(self,p):
        return bytes(p.memory.data[p.offset:]).split(b'\0',1)[0]
    def raw_count(self,p,n):
        return bytes(p.memory.data[p.offset:p.offset+n]) if p is not None else b'\0'*n
    def byte(self,p,n):return p.memory.data[p.offset+n]
    def store_byte(self,p,n,v):p.memory.data[p.offset+n]=v&255
    def read(self,p,n):
        if isinstance(p,Obj):
            if n==12:return p.flags
            if n==8:return {'str':abi.PY_TYPE_STR,'list':abi.PY_TYPE_LIST,'bytes':abi.PY_TYPE_BYTES}.get(p.kind,1000)
            if n==16:return len(p.value.encode())
        return p.memory.cells.get(p.offset+n,0 if n!=0 else None)
    def write(self,p,n,v):
        if isinstance(p,Obj):assert n==12;p.flags=v;return
        p.memory.cells[p.offset+n]=v
    def memset(self,p,v,n):
        p.memory.data[p.offset:p.offset+n]=bytes([v])*n
        for offset in range(0,n,8):self.write(p,offset,None)
    def memcpy(self,d,s,n):d.memory.data[d.offset:d.offset+n]=self.raw_count(s,n)
    def global_addr(self,k):
        key='address:'+k
        if key not in self.globals:self.globals[key]=self.alloc(8);self.write(self.globals[key],0,self.globals.get(k,0))
        return self.globals[key]
    def global_load(self,k):
        address=self.globals.get('address:'+k)
        return self.read(address,0) if address is not None else self.globals.get(k)
    def global_store(self,k,v):
        self.globals[k]=v
        address=self.globals.get('address:'+k)
        if address is not None:self.write(address,0,v)
    def define(self,k,v):self.globals[k]=v
    def cas(self,p,n,old,new,*_):
        was=self.read(p,n)
        if was==old:self.write(p,n,new)
        return was
    def rmw(self,op,p,n,v,*_):
        assert op in ('add', 'or'), op
        was=self.read(p,n)
        self.write(p,n,was+v if op=='add' else was|v)
        return was
    def pin(self,o):
        if isinstance(o,Obj):o.pins+=1;o.flags|=64
    def unpin(self,o):
        if isinstance(o,Obj):
            assert o.pins>0,(o.kind,o.value,'unbalanced pin')
            o.pins-=1;o.flags&=~64
    def take(self,p,prior):
        o=self.read(p,0);self.write(p,0,None)
        self.unpin(o)
        if isinstance(o,Obj) and prior:o.flags|=64
        return o
    def take_slot(self,p):
        # pcc_gc_take_slot: transfer the owner; nothing pinned (item 2 (d)).
        o=self.read(p,0);self.write(p,0,None)
        return o
    def register(self,p):h=object();self.handles[h]=p;return h
    def copy_lease(self,d,s):
        o=self.read(s,0);self.write(d,0,o)
        key=id(o);self.leases[key]=self.leases.get(key,0)+1
        return 1
    def root_copy(self,d,s):
        # pcc_gc_root_copy: a status only; the one collector takes no lease.
        o=self.read(s,0);self.write(d,0,o)
        return 0
    def release_lease(self,s,t):
        assert t==1
        key=id(self.read(s,0));assert self.leases[key]>0
        self.leases[key]-=1
        if not self.leases[key]:del self.leases[key]
        return 0
    def swap_error(self,s):previous=self.read(s,0);self.write(s,0,self.error);self.error=previous
    def new_list(self,n):
        # py_list_new reserves capacity; its initial logical length is zero.
        if self.fail_state:return None
        result=Obj('list',[]);result.capacity=max(4,n);return result
    def list_get(self,o,i):
        if i<0:i+=len(o.value)
        return o.value[i] if 0<=i<len(o.value) else None
    def list_set(self,o,i,v):
        # Internal py_list_set is deliberately non-raising on invalid indices.
        if i<0:i+=len(o.value)
        if 0<=i<len(o.value):o.value[i]=v
    def list_setitem(self,o,i,v):
        if i<0:i+=len(o.value)
        if 0<=i<len(o.value):o.value[i]=v;return 0
        self.error=Obj('exception',(5,'list assignment index out of range'));return -1
    def list_append(self,o,v):
        o.value.append(v);o.capacity=max(o.capacity,len(o.value))
    def getattr(self,o,name):
        name=self.raw(name).decode()
        if name in o.attrs:return o.attrs[name]
        raise AttributeError(name)
    def call(self,fn,args,kwargs):
        entry,captures,*bound=fn.value
        return entry(captures,Obj('tuple',bound+args.value))
    def setattr(self,o,name,v):
        if self.fail_setattr and o.kind=='instance':self.error=Obj('exception',(19,'injected setattr'));return -1
        o.attrs[self.raw(name).decode()]=v;return 0
    def new_weakref(self,target,callback):
        def call(_):
            saved=self.error;self.error=None
            callback.value[0](callback.value[1],Obj('tuple',[self.none]))
            self.error=saved
        return Obj('weakref',weakref.ref(target,call))
    def path_call(self,func,*args):
        try:return func(*args) or 0
        except OSError as exc:return -exc.errno
    def errno_message(self,number,buffer,size):
        data=os.strerror(number).encode()[:size-1]+b"\0"
        buffer.memory.data[:len(data)]=data
        return 0
    def mkdir(self,p,mode):return self.path_call(os.mkdir,self.raw(p),mode)
    def chmod(self,p,mode):return self.path_call(os.chmod,self.raw(p),mode)
    def access(self,p,mode):return 0 if os.path.exists(self.raw(p)) else -2
    def stat_kind(self,p):
        path=self.raw(p);return 2 if os.path.isdir(path) else 1 if os.path.exists(path) else 0
    def readlink(self,p,buffer,size):
        try:data=os.fsencode(os.readlink(self.raw(p)))
        except OSError as exc:return -exc.errno
        buffer.memory.data[buffer.offset:buffer.offset+min(size,len(data))]=data[:size];return len(data)
    def unlinkat(self,p,directory):return self.path_call(os.rmdir if directory else os.unlink,self.raw(p))
    def directory_open(self,p):
        try:return iter(os.listdir(self.raw(p)))
        except OSError:return None
    def directory_next(self,it):
        try:return self.cstr(os.fsdecode(next(it)))
        except StopIteration:return None
    def string(self,s):return Obj('str',s)
