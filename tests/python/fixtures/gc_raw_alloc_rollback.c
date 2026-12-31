#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern int64_t pcc_py_gc_managed_pointer_cap,pcc_py_gc_managed_pointer_count;
extern int64_t pcc_allocator_live_requested_bytes(void);
extern int64_t pcc_allocator_mapped_bytes(void);
extern void pcc_allocator_set_trace_function(void (*)(void *,int64_t));
static uintptr_t allocation;
static int acquired,released;
static void trace_rollback(void *block,int64_t size){
  if(size==32768){
    allocation=(uintptr_t)block;
    ++acquired;
  }else if(size==-1 && (uintptr_t)block==allocation && allocation!=0){
    ++released;
  }
}

extern int open(const char*,int,...);
extern long read(int,void*,unsigned long);
extern int close(int);
extern int getpagesize(void);
struct Lim { uint64_t cur,max; };
extern int getrlimit(int,struct Lim*);
extern int setrlimit(int,const struct Lim*);
static struct {
  PyObjectHeader header; int64_t len,cap; PyObject **items;
} images[10000];

static uint64_t vm_bytes(void){
  char buf[128];
  int fd=open("/proc/self/statm",0);
  if(fd<0)return 0;
  long n=read(fd,buf,sizeof buf);close(fd);
  if(n<=0)return 0;
  uint64_t pages=0;
  for(int i=0;i<n;i++){if(buf[i]<'0'||buf[i]>'9')break;pages=pages*10+(buf[i]-'0');}
  return pages*(uint64_t)getpagesize();
}
int main(void){
  py_gc_init();py_gc_disable();
  PyObject *warm=pcc_gc_alloc(32768,PY_TYPE_LIST,0);
  if(!warm)return 1;py_decref(warm);
  int used=0;
  while(pcc_py_gc_managed_pointer_cap<16384||
        pcc_py_gc_managed_pointer_count<pcc_py_gc_managed_pointer_cap/2){
    if(used>=10000)return 2;
    images[used].header.refcount=1;
    images[used].header.type_tag=PY_TYPE_LIST;
    if(pcc_gc_pointer_register((PyObject*)&images[used])<0)return 3;
    ++used;
  }
  int64_t cap=pcc_py_gc_managed_pointer_cap,keys=pcc_py_gc_managed_pointer_count;
  if(cap!=16384||keys!=cap/2)return 4;
  const int64_t requested=32768;
  uint64_t vm=vm_bytes();if(!vm)return 5;
  struct Lim old,n;
  if(getrlimit(9,&old))return 6;
  n=old;n.cur=vm+131072;
  if(n.cur>old.max||setrlimit(9,&n))return 7;
  int64_t before=pcc_allocator_live_requested_bytes(),map_before=pcc_allocator_mapped_bytes();
  pcc_allocator_set_trace_function(trace_rollback);
  PyObject *target=pcc_gc_alloc(requested,PY_TYPE_LIST,0);
  pcc_allocator_set_trace_function(NULL);
  int64_t after=pcc_allocator_live_requested_bytes(),map_after=pcc_allocator_mapped_bytes();
  int64_t keys_after=pcc_py_gc_managed_pointer_count,cap_after=pcc_py_gc_managed_pointer_cap;
  if(setrlimit(9,&old))return 8;
  printf("cap=%lld keys=%lld raw_result=%d requested_delta=%lld mapped_delta=%lld cap_after=%lld keys_after=%lld acquired=%d released=%d\n",
         (long long)cap,(long long)keys,target!=NULL,(long long)(after-before),(long long)(map_after-map_before),
         (long long)cap_after,(long long)keys_after,acquired,released);
  if(target)py_decref(target);
  /* With the ordinary limit restored, publication and retirement still work. */
  PyObject *recovered=pcc_gc_alloc(requested,PY_TYPE_LIST,0);
  if(!recovered||pcc_py_gc_managed_pointer_count!=keys+1)return 10;
  py_decref(recovered);
  if(pcc_py_gc_managed_pointer_count!=keys)return 11;
  for(int i=0;i<used;i++)if(pcc_gc_pointer_unregister((PyObject*)&images[i])<0)return 9;
  return 0;
}
