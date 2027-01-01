"""A dynamic image admitted by a constructor survives failed import."""
from pathlib import Path

from tests.python.runtime_body_model import load_functions

SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_extension_loader_runtime.py"
FUNCTIONS = {"_find_retained_extension_image", "_open_retained_extension_image",
             "_find_code_owner", "_retain_extension_code", "_native_extension_import_into"}


class Loader:
    def __init__(self):
        self.n = 100
        self.records = {}
        self.heads = {}
        self.opens = []
        self.frees = []
        self.errors = []
        self.fail = None
        self.symbol = 0
        self.open_result = 77
        self.env = dict(ptr_is_null=lambda p: int(p == 0 or p is None),
                        int_to_ptr=lambda p: p, ptr_to_int=lambda p: p,
                        null=lambda: 0, global_addr=lambda n: n,
                        _cstr_equal=lambda a,b:int(a==b), cstr=lambda x:x,
                        malloc=self.malloc, free=self.free,
                        _duplicate_cstr=self.duplicate, load_ptr=self.read,
                        store_ptr=self.write, store_i64=self.write,
                        atomic_load_i64=self.atomic_load, atomic_cas_i64=self.cas,
                        dynamic_library_open_global=self.open, dlerror=lambda: "open failed" if self.open_result==0 else 0,
                        _runtime_error=lambda p,d:self.errors.append((p,d)),
                        C_POINTER_SIZE=8, _MI_OUTPUT=4,
                        load_i8=lambda s,i:ord(s[i]) if i<len(s) else 0,
                        py_sys_modules_import_cached=lambda _:0, py_err_occurred=lambda:0,
                        _made_its_only_module=lambda _:0, py_compiled_module_ensure_parent_packages=lambda _:0,
                        pcc_capi_publish_exceptions=lambda:0,pcc_capi_publish_linked_classes=lambda:0,
                        target_sys_platform=lambda:"linux",pcc_capi_fork_ready=lambda:None,
                        _slots_export=lambda *a:0,
                        _init_symbol=lambda n,p:p+n if self.fail!="symbol" else 0,
                        dynamic_library_symbol=lambda *a:self.symbol,
                        pcc_capi_type_type_ready=lambda:None,pcc_extension_call_ptr0=lambda _:0)
        load_functions(SOURCE, FUNCTIONS, self.env)

    def malloc(self, size):
        if self.fail == size:
            return 0
        self.n += 1
        self.records[self.n] = {}
        return self.n

    def free(self, p):
        self.frees.append(p)
        self.records.pop(p, None)

    def duplicate(self, p):
        return 0 if self.fail == "path" else p

    def read(self, p, offset):
        return (p if isinstance(p, dict) else self.records[p]).get(offset,0)

    def write(self, p, offset, value):
        (p if isinstance(p, dict) else self.records[p])[offset]=value

    def atomic_load(self, p, offset, order):
        assert offset==0 and order=="acquire"
        return self.heads.get(p,0)

    def cas(self, p, offset, previous, new, success, failure):
        assert (offset,success,failure)==(0,"acq_rel","acquire")
        old=self.heads.get(p,0)
        if old==previous:
            self.heads[p]=new
        return old

    def open(self,path):
        self.opens.append(path)
        return self.open_result

    def import_image(self, path="x.so"):
        self.env["_native_extension_import_into"]("ext",path,0,{})


def test_symbol_failure_retains_image_but_not_module_search_site():
    model=Loader()
    model.import_image()
    image=model.heads["pcc_extension_image_owners"]
    assert model.read(image,8)==77
    assert model.opens==["x.so"] and "pcc_extension_code_owners" not in model.heads
    assert model.errors[-1][0]=="dlsym failed"
    model.import_image()
    assert model.opens==["x.so"]
    assert model.heads["pcc_extension_image_owners"]==image


def test_owner_allocation_failures_do_not_run_constructors():
    for fail in (24,"path"):
        model=Loader()
        model.fail=fail
        model.import_image()
        assert not model.opens and not model.records and not model.heads
        assert model.errors


def test_open_failure_releases_only_private_record():
    model=Loader()
    model.open_result=0
    model.import_image()
    assert model.opens==["x.so"] and not model.records and not model.heads
    assert model.errors[-1][0]=="dlopen failed"


def test_post_open_symbol_and_code_owner_allocation_failure_keep_image():
    for fail in ("symbol",40):
        model=Loader()
        model.fail=fail
        model.symbol=88
        model.import_image()
        assert model.opens==["x.so"] and "pcc_extension_code_owners" not in model.heads
        assert model.env["_find_retained_extension_image"]("x.so")==77


def test_later_success_separately_publishes_code_owner_and_reuses_image():
    model=Loader()
    model.import_image()
    model.symbol=88
    model.import_image()
    assert model.opens==["x.so"]
    owner=model.heads["pcc_extension_code_owners"]
    assert model.read(owner,8)==77 and model.read(owner,32)=="x.so"
    assert owner!=model.heads["pcc_extension_image_owners"]


def test_distinct_paths_do_not_reuse_wrong_image():
    model=Loader()
    model.import_image("left.so")
    model.open_result=78
    model.import_image("right.so")
    assert model.opens==["left.so","right.so"]
    assert model.env["_find_retained_extension_image"]("left.so")==77
    assert model.env["_find_retained_extension_image"]("right.so")==78


def test_interleaved_publication_preserves_other_open_reference():
    model=Loader()
    old_cas=model.cas
    inserted=[]
    def competing_publish(p,offset,previous,new,success,failure):
        if not inserted and p=="pcc_extension_image_owners":
            competitor=model.malloc(24)
            model.write(competitor,0,"other.so")
            model.write(competitor,8,78)
            model.write(competitor,16,previous)
            model.heads[p]=competitor
            inserted.append(competitor)
        return old_cas(p,offset,previous,new,success,failure)
    model.env["atomic_cas_i64"]=competing_publish
    model.import_image()
    assert model.env["_find_retained_extension_image"]("x.so")==77
    assert model.env["_find_retained_extension_image"]("other.so")==78
    assert model.read(model.heads["pcc_extension_image_owners"],16)==inserted[0]
