"""Translate real ordinary-instance and C-extension type classification."""
from pathlib import Path
import ast,hashlib,sys
from pcc.proof import extract
from pcc.proof import extract_view_prepare_scalar as scalar
from pcc.proof.extract_root_transfer import normalized
from pcc.proof.extract_primary_side_index import function
ROOT=scalar.ROOT
PINS={
 ("py_class.py","_ptr_can_have_header"):"0723fa590fe907f6bd6042d73d8084f8030a0e9c56a7614513f0dc61c071e03c",
 ("py_class.py","_ptr_is_class_of_validated_instance"):"959919ff6829a38cff612782d858ceb36edd2739d59a6dc1880476de0f8851b1",
 ("py_class.py","_ptr_is_instance"):"c8492228be862ab744e1836af4455c6513905e378eacbbf98482a7c2ddd67cbd",
 ("py_class_members.py","_is_c_object"):"5bc16e4804554c58db053498d22e94471de88760186d0248934ff46e0e8736bd",
 ("py_capi_type_runtime.py","pcc_capi_is_cext_type_tag"):"72729bbc8a38a38e34081b8b45a5c1f59b09228ed257a13e81d157fd2d7dfe7b",
}
HEADER='''"""Actual payload classifiers. Managed-index and C type count snapshots
are explicit source-read interfaces, not ownership assumptions."""
from __future__ import annotations
from pcc.proof.memory import (
    Done,Memory,Out,Ptr,World,bind,is_null,is_tagged,item,load_number,load_ptr,
)
from pcc.proof.runtime import Bool,Int,Fn,nonneg


'''
class Classifier(extract.Function):
    def value(self,node,env,kind,then):
        if isinstance(node,ast.Constant) and type(node.value) is bool and kind=="Bool":
            return then(str(node.value))
        return super().value(node,env,kind,then)

def translate(root=ROOT):
    root=Path(root)
    scalar.translate(root)
    for (file,name),digest in PINS.items():
        tree=ast.parse((root/file).read_text())
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
            raise ValueError("unsupported payload classifier: "+name)
    module=extract.collector_module()
    module.functions["pcc_gc_pointer_is_managed"]=(("Ptr",),"Int",False)
    prior=extract.ANNOTATIONS.get("bool")
    extract.ANNOTATIONS["bool"]="Bool"
    try:
        for file,names in (("py_class.py",("_ptr_can_have_header","_ptr_is_class_of_validated_instance","_ptr_is_instance")),
            ("py_capi_type_runtime.py",("pcc_capi_is_cext_type_tag",)),("py_class_members.py",("_is_c_object",))):
            found=module.parse(str(root/file))
            for name in names:Classifier(module,found[name]).write()
    finally:
        if prior is None:del extract.ANNOTATIONS["bool"]
        else:extract.ANNOTATIONS["bool"]=prior
    header,class_tag,instance,cext,c_object=module.lines
    if module.globals!={"pcc_capi_cext_type_count":0}:
        raise ValueError("changed C type count source")
    header=header.replace("o: Ptr) -> Out[Bool]:","o: Ptr, managed: Fn[Memory,Ptr,Out[Int]]) -> Out[Bool]:",1)
    header=header.replace("pcc_gc_pointer_is_managed(w, m, o)","managed(m)(o)")
    instance=instance.replace("o: Ptr) -> Out[Bool]:","o: Ptr, managed: Fn[Memory,Ptr,Out[Int]]) -> Out[Bool]:",1)
    instance=instance.replace("ptr_can_have_header(w, m, o)","ptr_can_have_header(w, m, o, managed)")
    cext=cext.replace("type_tag: Int) -> Out[Int]:","type_tag: Int, cext_count: Int) -> Out[Int]:",1)
    cext=cext.replace("load_number(m, Global(0), 0)","Done(m, cext_count)")
    c_object=c_object.replace("value: Ptr) -> Out[Int]:","value: Ptr, cext_count: Int) -> Out[Int]:",1)
    c_object=c_object.replace("pcc_capi_is_cext_type_tag(w, m, t1)","pcc_capi_is_cext_type_tag(w, m, t1, cext_count)")
    return HEADER+"\n\n".join([header,class_tag,instance,cext,c_object])

if __name__=="__main__":
    sys.stdout.write(translate())
