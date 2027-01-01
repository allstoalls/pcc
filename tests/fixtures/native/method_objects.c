/* What py_instance_bind_method makes: one object, for a function object and
 * for the address of a C function, whose call puts the receiver first. */
extern void *py_tuple_new(long n);
extern void py_tuple_set_item(void *p,long i,void *v);
extern void *py_tuple_get(void *p,long i);
extern long py_tuple_len(void *p);
extern void *py_str_new(const char *s,long n);
extern const char *py_str_utf8(void *s);
extern void *py_dict_new(void);
extern void py_dict_set(void *d,void *k,void *v);
extern void *py_func_new_named(void *entry,void *captures,const char *name);
extern void *py_instance_bind_method(void *method,void *receiver,const char *name);
extern void *py_bound_method_function(void *m);
extern void *py_bound_method_self(void *m);
extern void *py_func_call_kwargs(void *f,void *args,void *kwargs);
extern void *py_obj_getattr(void *o,const char *name);
extern long pcc_gc_metric_allocation_count(void);
extern long py_err_occurred(void);
extern void py_clear_exception(void);
extern long pcc_gc_collect(long full);
extern void py_incref(void *p);
extern void py_decref(void *p);
extern void pcc_gc_frame_enter(void *map,void *slots);
extern void pcc_gc_frame_leave(void *slots);
extern void pcc_gc_store_root_take(void *slot,void *p);
extern void pcc_gc_store_root(void *slot,void *p);
extern int printf(const char *,...);
static void *tag(long x){return (void *)((x<<1)|1);}
static void *entry(void *captures,void *args){
  (void)captures;
  py_incref(args);
  return args;
}
static void *pair(void *a,void *b,void *c,void *d,long n){
  void *values[4]={a,b,c,d};void *t=py_tuple_new(n);
  for(long i=0;i<n;i++)py_tuple_set_item(t,i,values[i]);
  return t;
}
static void *alone(void *self){return pair(self,0,0,0,1);}
static void *one(void *self,void *a){return pair(self,a,0,0,2);}
static void *two(void *self,void *a,void *b){return pair(self,a,b,0,3);}
static void *three(void *self,void *a,void *b,void *c){return pair(self,a,b,c,4);}
static void *numbers(long n){
  void *t=py_tuple_new(n);
  for(long i=0;i<n;i++)py_tuple_set_item(t,i,tag(i+1));
  return t;
}
/* The answer has the receiver and then 1, 2, ... */
static int fits(void *answer,void *receiver,long given){
  if(!answer||py_err_occurred()||py_tuple_len(answer)!=given+1)return 0;
  int good=1;
  for(long i=0;i<=given;i++){
    void *v=py_tuple_get(answer,i);
    if(v!=(i?tag(i):receiver))good=0;
    py_decref(v);
  }
  return good;
}
static int method(void *callable,void *receiver,long given,int object){
  void *roots[4]={0,0,0,0};int map[1]={4};int good=1;
  pcc_gc_frame_enter(map,roots);
  long before=pcc_gc_metric_allocation_count();
  for(long i=0;i<1000;i++){
    void *b=py_instance_bind_method(callable,receiver,"method");
    if(!b)return 0;
    py_decref(b);
  }
  if(pcc_gc_metric_allocation_count()-before!=1000)good=0;
  pcc_gc_store_root_take(&roots[0],py_instance_bind_method(callable,receiver,"method"));
  pcc_gc_store_root_take(&roots[1],numbers(given));
  if(pcc_gc_collect(1)<0)good=0;
  pcc_gc_store_root_take(&roots[2],py_func_call_kwargs(roots[0],roots[1],0));
  if(!fits(roots[2],receiver,given))good=0;
  void *function=py_bound_method_function(roots[0]);
  if(function!=(object?callable:0))good=0;
  if(function)py_decref(function);
  void *self=py_bound_method_self(roots[0]);
  if(self!=receiver)good=0;
  py_decref(self);
  void *name=py_obj_getattr(roots[0],"__name__");
  if(!name||py_str_utf8(name)[0]!='m')good=0;
  if(name)py_decref(name);
  void *doc=py_obj_getattr(roots[0],"__doc__");
  if(doc)py_decref(doc);
  py_clear_exception();
  for(int i=0;i<4;i++)pcc_gc_store_root(&roots[i],0);
  pcc_gc_frame_leave(roots);
  return good;
}
static int refused(void *callable,void *receiver,long given,int keywords){
  void *roots[3]={0,0,0};int map[1]={3};
  pcc_gc_frame_enter(map,roots);
  pcc_gc_store_root_take(&roots[0],py_instance_bind_method(callable,receiver,"method"));
  pcc_gc_store_root_take(&roots[1],numbers(given));
  if(keywords){
    pcc_gc_store_root_take(&roots[2],py_dict_new());
    void *key=py_str_new("k",1);
    py_dict_set(roots[2],key,tag(1));
    py_decref(key);
  }
  void *answer=py_func_call_kwargs(roots[0],roots[1],roots[2]);
  int good=!answer&&py_err_occurred();
  py_clear_exception();
  for(int i=0;i<3;i++)pcc_gc_store_root(&roots[i],0);
  pcc_gc_frame_leave(roots);
  return good;
}
int main(void){
  void *roots[3]={0,0,0};int map[1]={3};
  pcc_gc_frame_enter(map,roots);
  pcc_gc_store_root_take(&roots[0],py_tuple_new(0));
  pcc_gc_store_root_take(&roots[1],py_func_new_named((void *)entry,roots[0],"made"));
  pcc_gc_store_root_take(&roots[2],py_str_new("a receiver",10));
  printf("function %d %d\n",method(roots[1],roots[2],0,1),method(roots[1],roots[2],5,1));
  pcc_gc_store_root_take(&roots[1],py_instance_bind_method(roots[1],tag(7),"inner"));
  void *nested=py_instance_bind_method(roots[1],roots[2],"method");
  void *args=numbers(1);
  void *answer=py_func_call_kwargs(nested,args,0);
  void *first=py_tuple_get(answer,0);void *second=py_tuple_get(answer,1);void *third=py_tuple_get(answer,2);
  printf("method of a method %d\n",py_tuple_len(answer)==3&&first==tag(7)&&second==roots[2]&&third==tag(1));
  py_decref(second);py_decref(answer);py_decref(args);py_decref(nested);
  printf("address %d %d %d %d\n",method((void *)alone,roots[2],0,0),method((void *)one,roots[2],1,0),
         method((void *)two,roots[2],2,0),method((void *)three,roots[2],3,0));
  printf("refused %d %d\n",refused((void *)three,roots[2],4,0),refused((void *)one,roots[2],1,1));
  for(int i=0;i<3;i++)pcc_gc_store_root(&roots[i],0);
  pcc_gc_frame_leave(roots);
  return pcc_gc_collect(1)<0;
}
