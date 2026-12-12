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
extern void *py_class_new(const char*,void*,int,void*,int);
extern void *py_instance_new(void*);
extern void py_class_add_method(void*,const char*,void*);
extern int py_class_setattr_raw(void*,const char*,void*);
extern int py_instance_setattr(void*,const char*,void*);
extern void *py_obj_load_method(void*,const char*,void**);
extern void *py_obj_call_method(void*,void*,void*);
extern void *py_obj_getattr(void*,const char*);
static int exercise(long long loops,int dynamic){
 void *r[7]={0,0,0,0,0,0,0};int map[1]={7};pcc_gc_frame_enter(map,r);
 pcc_gc_store_root_take(&r[0],make_function(1,0));
 pcc_gc_store_root_take(&r[1],py_class_new("Subject",0,0,0,0));
 py_class_add_method(r[1],"method",r[0]);
 if(py_class_setattr_raw(r[1],"method",r[0]))return 10;
 pcc_gc_store_root_take(&r[2],py_instance_new(r[1]));
 if(dynamic&&py_instance_setattr(r[2],"extra",tag(3)))return 11;
 pcc_gc_store_root_take(&r[3],py_tuple_new(1));put(r[3],0,tag(42));
 if(!r[0]||!r[1]||!r[2]||py_err_occurred())return 12;
 long long before=pcc_gc_metric_allocation_count(),direct=0;
 for(long long i=0;i<loops;i++){
   void *receiver=0;
   pcc_gc_store_root_take(&r[4],py_obj_load_method(r[2],"method",&receiver));
   if(!r[4]||py_err_occurred())return 13;
   if(receiver){if(receiver!=r[2]||r[4]!=r[0])return 14;direct++;}
   void *v=py_obj_call_method(r[4],receiver,r[3]);
   if(v!=tag(7)||py_err_occurred())return 15;
   py_decref(v);pcc_gc_store_root(&r[4],0);
 }
 printf("dyn=%d direct=%lld allocations=%lld\n",dynamic,direct,pcc_gc_metric_allocation_count()-before);
 pcc_gc_store_root_take(&r[5],py_obj_getattr(r[2],"method"));
 pcc_gc_store_root_take(&r[6],py_obj_getattr(r[2],"method"));
 if(!r[5]||!r[6]||r[5]==r[6]||r[5]==r[0]||r[6]==r[0])return 16;
 // A class function loaded earlier must survive replacement during argument evaluation.
 void *receiver=0;
 pcc_gc_store_root_take(&r[4],py_obj_load_method(r[2],"method",&receiver));
 if(!r[4]||py_class_setattr_raw(r[1],"method",tag(99)))return 17;
 void *v=py_obj_call_method(r[4],receiver,r[3]);
 if(v!=tag(7)||py_err_occurred())return 18;py_decref(v);
 receiver=0;pcc_gc_store_root_take(&r[4],py_obj_load_method(r[2],"method",&receiver));
 if(r[4]!=tag(99)||receiver||py_err_occurred())return 19;
 if(py_class_setattr_raw(r[1],"method",r[0]))return 20;
 // Instance function values are not descriptors and must not receive self.
 if(py_instance_setattr(r[2],"method",r[0]))return 21;
 receiver=0;pcc_gc_store_root_take(&r[4],py_obj_load_method(r[2],"method",&receiver));
 if(r[4]!=r[0]||receiver||py_err_occurred())return 22;
 if(pcc_gc_collect(1)<0)return 23;
 for(int i=0;i<7;i++)pcc_gc_store_root(&r[i],0);pcc_gc_frame_leave(r);return 0;
}
int main(void){int rc=exercise(1000,0);if(rc)return rc;return exercise(1000,1);}
