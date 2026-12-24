"""``__fspath__`` as the runtime's open functions call it."""
from tests.python.owned_runtime_model import Obj
from tests.python.test_owned_fdopen_provider import FileRuntime


def test_fspath_rejects_wrong_result_and_preserves_user_error():
    runtime=FileRuntime();cls=Obj('class');path=runtime.instance(cls)
    cls.attrs['__fspath__']=Obj('func',(lambda c,a:12,None))
    assert runtime.ns['py_file_fspath'](path) is None
    assert runtime.error.value[0]==3
    runtime.error=None
    original=Obj('exception',(2,'path error'))
    def fail(c,a):runtime.error=original;return None
    cls.attrs['__fspath__']=Obj('func',(fail,None))
    assert runtime.ns['py_file_fspath'](path) is None and runtime.error is original
    assert not runtime.frames and not runtime.leases


def test_fspath_does_not_accept_instance_override():
    runtime=FileRuntime();path=Obj('instance')
    path.attrs['__fspath__']=Obj('func',(lambda c,a:runtime.string('/tmp'),None))
    assert runtime.ns['py_file_fspath'](path) is None
    assert runtime.error.value[0]==3 and not runtime.frames and not runtime.leases
