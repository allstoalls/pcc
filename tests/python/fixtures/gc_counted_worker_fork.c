#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
extern int64_t pcc_posix_fork(void);
extern int64_t pcc_posix_call_blocking(int64_t,int64_t,int64_t,int64_t,int64_t,int64_t,int64_t);
extern int64_t pcc_gc_backend0_full_begin(void);
extern int64_t pcc_gc_backend0_full_counter(int64_t);
extern int64_t pcc_gc_backend0_full_set_concurrent(int64_t);
extern int64_t pcc_gc_backend0_full_set_slice_us(int64_t);
extern void pcc_counted_objects_prepare(void);
extern void *pcc_gc_full_worker_handle;
int main(void) {
  py_gc_init(); py_gc_disable();
  PyObject *old=py_list_new(0);
  for(int i=0;i<32000;++i){PyObject *o=py_list_new(0);py_list_append(old,o);py_decref(o);}
  if(py_gc_collect())return 1;
  pcc_gc_backend0_full_set_concurrent(1);pcc_gc_backend0_full_set_slice_us(0);py_gc_enable();
  if(!pcc_gc_backend0_full_begin())return 2;
  while(!pcc_gc_backend0_full_counter(4))pcc_thread_safepoint();
  if(!pcc_gc_full_worker_handle)return 3;
  int64_t child=pcc_posix_fork();
  if(child<0){printf("fork=%lld\n",(long long)child);return 4;}
  if(child==0){
    if(pcc_gc_backend0_full_counter(5)!=0||!pcc_gc_full_worker_handle)return 5;
    pcc_counted_objects_prepare();
    if(pcc_gc_backend0_full_counter(5)!=0||pcc_gc_full_worker_handle)return 6;
    if(py_gc_collect()||py_list_len(old)!=32000)return 7;
    puts("child joined copied handle, root intact");return 0;
  }
  int status=-1;
  int64_t waited=pcc_posix_call_blocking(61,child,(int64_t)(intptr_t)&status,0,0,0,0);
  if(waited!=child||status){printf("child=%lld waited=%lld status=%d\n",(long long)child,(long long)waited,status);return 8;}
  pcc_counted_objects_prepare();
  if(pcc_gc_full_worker_handle||pcc_gc_backend0_full_counter(5)||py_gc_collect()||py_list_len(old)!=32000)return 9;
  puts("parent joined own handle, root intact");return 0;
}
