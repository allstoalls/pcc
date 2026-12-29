extern void *py_tuple_new(long n);
extern void py_tuple_set_item(void *p,long i,void *v);
extern void *py_tuple_get(void *p,long i);
extern long py_tuple_len(void *p);
extern void *py_str_new(const char *s,long n);
extern void *py_func_new_named(void *entry,void *captures,const char *name);
extern void *py_instance_bind_method(void *method,void *receiver,const char *name);
extern void *py_func_call_kwargs(void *f,void *args,void *kwargs);
extern long pcc_gc_metric_allocation_count(void);
extern long py_err_occurred(void);
extern void py_clear_exception(void);
extern long pcc_gc_collect(long full);
extern void py_decref(void *p);
extern void pcc_gc_frame_enter(void *map,void *slots);
extern void pcc_gc_frame_leave(void *slots);
extern void pcc_gc_store_root_take(void *slot,void *p);
extern void pcc_gc_store_root(void *slot,void *p);
extern void *pcc_gc_take_slot(void *slot);
extern void *py_None;
extern void *py_True;
extern void *py_False;
extern int printf(const char *,...);
static void *entry(void *captures,void *args){
  (void)captures;
  if(py_tuple_len(args)!=3)return 0;
  return py_tuple_get(args,2);
}
static void *tag(long x){return (void *)((x<<1)|1);}
static void put(void *t,long i,void *v){py_tuple_set_item(t,i,v);}
static void put_owned(void *t,long i,void *v){put(t,i,v);py_decref(v);}
static void *make_function(int prepared,int malformed){
  void *roots[4]={0,0,0,0};int map[1]={4};
  pcc_gc_frame_enter(map,roots);
  pcc_gc_store_root_take(&roots[0],py_tuple_new(prepared?6:5));
  pcc_gc_store_root_take(&roots[1],py_tuple_new(5));
  void *magic=py_str_new("__pcc_func_signature_v1__",25);
  put(roots[0],0,magic);put_owned(roots[1],0,magic);
  for(int part=1;part<=4;part++){
    void *src=py_tuple_new(3);void *dst=py_tuple_new(2);
    if(part==1){
      put_owned(src,0,py_str_new("self",4));
      put_owned(src,1,py_str_new("x",1));
      put_owned(src,2,py_str_new("y",1));
    }else if(part==2){put(src,0,tag(0));put(src,1,tag(0));put(src,2,tag(0));}
    else if(part==3){put(src,0,py_False);put(src,1,py_False);put(src,2,py_True);}
    else{put(src,0,py_None);put(src,1,py_None);put(src,2,tag(7));}
    for(int j=0;j<2;j++){void *v=py_tuple_get(src,j+1);put_owned(dst,j,v);}
    if(malformed&&part==4)put(dst,1,tag(999));
    put_owned(roots[0],part,src);put_owned(roots[1],part,dst);
  }
  if(prepared)put(roots[0],5,roots[1]);
  pcc_gc_store_root_take(&roots[2],py_tuple_new(2));
  put_owned(roots[2],0,py_tuple_new(0));put(roots[2],1,roots[0]);
  pcc_gc_store_root_take(&roots[3],py_func_new_named((void *)entry,roots[2],"method"));
  for(int i=0;i<3;i++)pcc_gc_store_root(&roots[i],0);
  pcc_gc_frame_leave(roots);
  return pcc_gc_take_slot(&roots[3]);
}
/* PY_FLAG_TUPLE_BOUND_SIGNATURE of the signature that a function captures. */
static int compared(void *function){
  void *signature=py_tuple_get(*(void **)((char *)function+64),1);
  int flags=*(int *)((char *)signature+12);
  py_decref(signature);
  return (flags>>21)&1;
}
static int exercise(int prepared,int malformed,long loops,long *alloc,int *known){
  void *roots[4]={0,0,0,0};int map[1]={4};
  pcc_gc_frame_enter(map,roots);
  pcc_gc_store_root_take(&roots[0],make_function(prepared,malformed));
  pcc_gc_store_root_take(&roots[1],py_tuple_new(1));
  put(roots[1],0,tag(42));
  if(!roots[0]||!roots[1]||py_err_occurred())return 10;
  if(compared(roots[0]))return 15;
  long before=pcc_gc_metric_allocation_count();
  for(long i=0;i<loops;i++){
    void *b=py_instance_bind_method(roots[0],py_None,"method");
    if(!b||py_err_occurred())return 11;
    py_decref(b);
  }
  *alloc=pcc_gc_metric_allocation_count()-before;
  *known=compared(roots[0]);
  pcc_gc_store_root_take(&roots[2],py_instance_bind_method(roots[0],py_None,"method"));
  if(!roots[2])return 12;
  void *out=py_func_call_kwargs(roots[2],roots[1],0);
  if(out!=tag(7)||py_err_occurred())return 13;
  py_decref(out);
  if(pcc_gc_collect(1)<0)return 14;
  for(int i=0;i<4;i++)pcc_gc_store_root(&roots[i],0);
  pcc_gc_frame_leave(roots);
  return 0;
}
int main(void){
 long legacy=0,prepared=0,malformed=0;
 int first=0,second=0,third=0;
 int r=exercise(0,0,1000,&legacy,&first);if(r)return r;
 r=exercise(1,0,1000,&prepared,&second);if(r)return r;
 r=exercise(1,1,1000,&malformed,&third);if(r)return r;
 printf("legacy=%ld prepared=%ld malformed=%ld compared=%d%d%d\n",legacy,prepared,malformed,first,second,third);
 return 0;
}
