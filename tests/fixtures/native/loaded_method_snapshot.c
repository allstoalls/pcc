extern void *py_tuple_new(long long n);
extern void py_tuple_set_item(void *p,long long i,void *v);
extern void *py_tuple_get(void *p,long long i);
extern long long py_tuple_len(void *p);
extern void *py_str_new(const char *s,long long n);
extern void *py_func_new_named(void *entry,void *captures,const char *name);
extern void *py_instance_bind_method(void *method,void *receiver,const char *name);
extern void *py_func_call_kwargs(void *f,void *args,void *kwargs);
extern long long pcc_gc_metric_allocation_count(void);
extern int py_err_occurred(void);
extern void py_clear_exception(void);
extern long long pcc_gc_collect(long long full);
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
static void *tag(long long x){return (void *)((x<<1)|1);}
static void put(void *t,long long i,void *v){py_tuple_set_item(t,i,v);}
static void put_owned(void *t,long long i,void *v){put(t,i,v);py_decref(v);}
static void *make_function(int prepared,int malformed,long long default_value){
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
    else{put(src,0,py_None);put(src,1,py_None);put(src,2,tag(default_value));}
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
extern void *py_class_new(const char*,void*,int,void*,int);
extern void *py_instance_new(void*);
extern void py_class_add_method(void*,const char*,void*);
extern int py_class_setattr_raw(void*,const char*,void*);
extern void *py_obj_load_method_snapshot(void*,const char*,void**,void**);
extern void *py_obj_call_method_snapshot(void*,void*,void*,void*,void*);
extern void *py_obj_call_method_kwargs(void*,void*,void*,void*);
extern void pcc_gc_store_ptr(void*,void*,void*);
extern void *pcc_gc_load_ptr(void*,void*);
static int exercise(int prepared,int malformed){
 void *r[9]={0,0,0,0,0,0,0,0,0};int map[1]={9};pcc_gc_frame_enter(map,r);
 pcc_gc_store_root_take(&r[0],make_function(prepared,malformed,7));
 pcc_gc_store_root_take(&r[1],make_function(1,0,99));
 pcc_gc_store_root_take(&r[2],py_class_new("Subject",0,0,0,0));
 py_class_add_method(r[2],"method",r[0]);
 if(py_class_setattr_raw(r[2],"method",r[0]))return 10;
 pcc_gc_store_root_take(&r[3],py_instance_new(r[2]));
 pcc_gc_store_root_take(&r[4],py_tuple_new(1));put(r[4],0,tag(42));
 if(!r[0]||!r[1]||!r[2]||!r[3]||py_err_occurred())return 11;
 void *receiver=0;
 pcc_gc_store_root_take(&r[5],py_obj_load_method_snapshot(r[3],"method",&receiver,&r[6]));
 if(!r[5]||py_err_occurred())return 12;
 if(prepared&&!malformed){if(r[5]!=r[0]||receiver!=r[3]||!r[6])return 13;}
 else if(r[5]==r[0]||receiver||r[6])return 14;
 // Simulate replacement of the private capture/signature graph during an
 // argument callback. An old bound method observes its lookup-time defaults.
 // The prepared snapshot must retain the same graph without a wrapper.
 void *replacement=pcc_gc_load_ptr(r[1],(char*)r[1]+64);
 pcc_gc_store_ptr(r[0],(char*)r[0]+64,replacement);
 if(py_class_setattr_raw(r[2],"method",r[1]))return 15;
 if(pcc_gc_collect(1)<0)return 16;
 void *out=receiver?py_obj_call_method_snapshot(r[5],r[3],r[4],0,r[6]):py_obj_call_method_kwargs(r[5],0,r[4],0);
 if(out!=tag(7)||py_err_occurred())return 17;
 py_decref(out);
 // A later load sees the replacement, not the prior captured method.
 pcc_gc_store_root(&r[5],0);pcc_gc_store_root(&r[6],0);receiver=0;
 pcc_gc_store_root_take(&r[5],py_obj_load_method_snapshot(r[3],"method",&receiver,&r[6]));
 if(r[5]!=r[1]||receiver!=r[3]||!r[6])return 18;
 out=py_obj_call_method_snapshot(r[5],r[3],r[4],0,r[6]);
 if(out!=tag(99)||py_err_occurred())return 19;py_decref(out);
 for(int i=0;i<9;i++)pcc_gc_store_root(&r[i],0);pcc_gc_frame_leave(r);return 0;
}
int main(void){int rc=exercise(0,0);if(rc)return rc;rc=exercise(1,0);if(rc)return rc;rc=exercise(1,1);if(rc)return rc;printf("snapshot, legacy, malformed: exact\n");return 0;}
