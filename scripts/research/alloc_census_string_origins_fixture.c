extern void *py_str_new(const char*,long long);
extern void *py_str_concat(void*,void*);
extern void py_decref(void*);
extern int py_err_occurred(void);
extern void pcc_perf_alloc_whole_finish(void);
extern void pcc_gc_frame_enter(void*,void*);
extern void pcc_gc_frame_leave(void*);
extern void pcc_gc_store_root_take(void*,void*);
extern void pcc_gc_store_root(void*,void*);
int main(void){void *roots[3]={0,0,0};int map[1]={3};pcc_gc_frame_enter(map,roots);for(int i=0;i<100;i++){pcc_gc_store_root_take(&roots[0],py_str_new("one",3));pcc_gc_store_root_take(&roots[1],py_str_new("two",3));pcc_gc_store_root_take(&roots[2],py_str_concat(roots[0],roots[1]));if(!roots[0]||!roots[1]||!roots[2]||py_err_occurred())return 1;for(int j=0;j<3;j++)pcc_gc_store_root(&roots[j],0);}pcc_gc_frame_leave(roots);pcc_perf_alloc_whole_finish();return 0;}
