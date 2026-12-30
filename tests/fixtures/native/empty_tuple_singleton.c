extern void *py_tuple_new(long long n);
extern long long py_tuple_len(void *p);
extern void py_tuple_set_item(void *p,long long i,void *item);
extern void *PyTuple_New(long long n);
extern long long PyTuple_Size(void *p);
extern int PyTuple_SetItem(void *p,long long i,void *v);
extern int PyUnstable_Object_IsUniquelyReferenced(void *p);
extern long long pcc_capi_refcnt(void *p);
extern void pcc_capi_set_refcnt(void *p,long long n);
extern long long py_err_occurred(void);
extern void py_clear_exception(void);
extern long long pcc_gc_pointer_is_managed(void *p);
extern long long pcc_gc_metric_allocation_count(void);
extern void py_incref(void *p);
extern void py_decref(void *p);
extern void pcc_gc_pin(void *p);
extern void pcc_gc_unpin(void *p);
extern long long pcc_gc_collect(long long full);
extern void pcc_gc_frame_enter(void *map,void *slots);
extern void pcc_gc_frame_leave(void *slots);
extern void pcc_gc_store_root_take(void *slot,void *p);
extern void pcc_gc_store_root(void *slot,void *p);
extern void py_gc_track(void *p);
extern void py_gc_untrack(void *p);
extern long long py_gc_is_tracked(void *p);
extern long long pcc_thread_start(void **thread,void *(*entry)(void *),void *arg);
extern long long pcc_thread_join(void *thread,void **result);
extern void pcc_thread_safepoint(void);
extern int puts(const char *);
static void *worker(void *expected){
  void *roots[1]={0}; int map[1]={1};
  pcc_gc_frame_enter(map,roots);
  for(int i=0;i<10000;i++){
    void *p=py_tuple_new(0);
    if(p!=expected||py_tuple_len(p)!=0||!pcc_gc_pointer_is_managed(p))return (void *)1;
    pcc_gc_store_root_take(&roots[0],p);
    pcc_gc_store_root(&roots[0],0);
    if((i&255)==0)pcc_thread_safepoint();
  }
  pcc_gc_frame_leave(roots);
  return 0;
}
int main(void){
  void *roots[4]={0,0,0,0}; int map[1]={4};
  pcc_gc_frame_enter(map,roots);
  pcc_gc_store_root_take(&roots[0],py_tuple_new(0));
  pcc_gc_store_root_take(&roots[1],PyTuple_New(0));
  pcc_gc_store_root_take(&roots[2],py_tuple_new(1));
  pcc_gc_store_root_take(&roots[3],py_tuple_new(1));
  if(!roots[0]||!roots[1]||!roots[2]||!roots[3])return 10;
  if(roots[0]!=roots[1]||roots[2]==roots[3]||roots[0]==roots[2])return 11;
  if(PyTuple_Size(roots[0])!=0||py_tuple_len(roots[2])!=1)return 12;
  if(!pcc_gc_pointer_is_managed(roots[0]))return 13;
  long long rc=pcc_capi_refcnt(roots[0]);
  if(rc<=1||PyUnstable_Object_IsUniquelyReferenced(roots[0]))return 14;
  pcc_capi_set_refcnt(roots[0],1);
  if(pcc_capi_refcnt(roots[0])!=rc||PyUnstable_Object_IsUniquelyReferenced(roots[0]))return 15;
  long long itemrc=pcc_capi_refcnt(roots[2]);
  py_tuple_set_item(roots[0],0,roots[2]);
  if(pcc_capi_refcnt(roots[2])!=itemrc||py_tuple_len(roots[0])!=0)return 16;
  /* It takes a reference, also when it fails. */
  py_incref(roots[2]);
  if(PyTuple_SetItem(roots[0],0,roots[2])!=-1||!py_err_occurred())return 17;
  if(pcc_capi_refcnt(roots[2])!=itemrc)return 24;
  py_clear_exception();
  if(PyTuple_New(-1)!=0||!py_err_occurred())return 18;
  py_clear_exception();
  py_gc_track(roots[0]); if(py_gc_is_tracked(roots[0]))return 19;
  py_gc_untrack(roots[0]); if(py_gc_is_tracked(roots[0]))return 20;
  pcc_gc_pin(roots[0]);pcc_gc_unpin(roots[0]);
  py_incref(roots[0]);py_decref(roots[0]);
  void *threads[4]={0,0,0,0};
  for(int i=0;i<4;i++)if(pcc_thread_start(&threads[i],worker,roots[0]))return 21;
  for(int i=0;i<4;i++){void *result=0;if(pcc_thread_join(threads[i],&result)||result)return 22;}
  if(pcc_gc_collect(1)<0||py_tuple_len(roots[0])!=0||pcc_capi_refcnt(roots[0])!=rc)return 23;
  for(int i=0;i<4;i++)pcc_gc_store_root(&roots[i],0);
  pcc_gc_frame_leave(roots);
  puts("EMPTY_TUPLE_CORRECTNESS_OK");
  return 0;
}
