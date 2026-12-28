"""The ordinary Python loops shared with pcc_perf prim."""
import primitive_ops


CASES = {
    "core.primitive.loop": (primitive_ops.op_loop, 2016),
    "core.primitive.range": (primitive_ops.op_range, 2016),
    "core.primitive.call": (primitive_ops.op_call, 2016),
    "core.primitive.call_value": (primitive_ops.op_call_value, 2016),
    "core.primitive.loaded_method": (primitive_ops.op_loaded_method, 192),
    "core.primitive.snapshot_method": (primitive_ops.op_snapshot_method, 2272),
    "core.primitive.kwcall": (primitive_ops.op_kwcall, 6048),
    "core.primitive.method": (primitive_ops.op_method, 192),
    "core.primitive.attr": (primitive_ops.op_attr, 2016),
    "core.primitive.instance": (primitive_ops.op_instance, 64),
    "core.primitive.tuple": (primitive_ops.op_tuple, 64),
    "core.primitive.list": (primitive_ops.op_list, 64),
    "core.primitive.dict": (primitive_ops.op_dict, 128),
    "core.primitive.dict_get": (primitive_ops.op_dict_get, 128),
    "core.primitive.dict_set": (primitive_ops.op_dict_set, 2),
    "core.primitive.list_append": (primitive_ops.op_list_append, 64),
    "core.primitive.list_iter": (primitive_ops.op_list_iter, 544),
    "core.primitive.str_concat": (primitive_ops.op_str_concat, 448),
    "core.primitive.int_str": (primitive_ops.op_int_str, 118),
    "core.primitive.fstring": (primitive_ops.op_fstring, 374),
    "core.primitive.encode": (primitive_ops.op_encode, 64),
    "core.primitive.json": (primitive_ops.op_json, 5504),
    "core.primitive.closure": (primitive_ops.op_closure, 2080),
    "core.primitive.try": (primitive_ops.op_try, 2080),
    "core.primitive.raise": (primitive_ops.op_raise, 64),
    "core.primitive.generator": (primitive_ops.op_generator, 2080),
    "core.primitive.clock": (primitive_ops.op_clock, 64),
}
