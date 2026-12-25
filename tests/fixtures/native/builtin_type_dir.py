# dir() of a builtin type lists the attributes that its instances have.
import types


def made():
    yield


for kind, names in (
    (types.CodeType, "co_argcount co_flags co_name co_varnames replace"),
    (types.FrameType, "clear f_back f_code f_lineno f_locals"),
    (types.TracebackType, "tb_frame tb_lineno tb_next"),
    (types.GeneratorType, "gi_frame send throw"),
    (types.ModuleType, "__annotations__ __dict__"),
):
    listed = dir(kind)
    print(kind.__name__, [name in listed for name in names.split()], listed == sorted(set(listed)),
          "__pcc_attributes__" in listed)
print("co_flags" in dir(made.__code__), "gi_frame" in dir(made()))
