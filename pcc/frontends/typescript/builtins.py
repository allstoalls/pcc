"""What of the standard library a program can use, and the routine for each function."""
from .blocks import PACKED

INFINITY = float("inf")

# Global constants and those of the library objects.
VALUES = {
    "NaN": float("nan"), "Infinity": INFINITY,
    "Number.MAX_SAFE_INTEGER": 9007199254740991.0, "Number.MIN_SAFE_INTEGER": -9007199254740991.0,
    "Number.MAX_VALUE": 1.7976931348623157e308, "Number.MIN_VALUE": 5e-324, "Number.EPSILON": 2.0 ** -52,
    "Number.POSITIVE_INFINITY": INFINITY, "Number.NEGATIVE_INFINITY": -INFINITY, "Number.NaN": float("nan"),
    "Math.PI": 3.141592653589793, "Math.E": 2.718281828459045, "Math.LN2": 0.6931471805599453,
    "Math.LN10": 2.302585092994046, "Math.LOG2E": 1.4426950408889634, "Math.LOG10E": 0.4342944819032518,
    "Math.SQRT2": 1.4142135623730951, "Math.SQRT1_2": 0.7071067811865476,
}

# path -> number of the constant
SYMBOLS = {"Symbol.iterator": 0, "Symbol.asyncIterator": 1, "Symbol.hasInstance": 2, "Symbol.toPrimitive": 3,
           "Symbol.toStringTag": 4, "Symbol.match": 5, "Symbol.matchAll": 6, "Symbol.replace": 7, "Symbol.search": 8,
           "Symbol.split": 9, "Symbol.species": 10}
# What each kind of value has under `Symbol.iterator`.
ITERATION = {"array": "Array.prototype.values", "text": "String.prototype.[Symbol.iterator]",
             "map": "Map.prototype.entries", "set": "Set.prototype.values",
             "iterator": "Iterator.prototype.[Symbol.iterator]",
             "generator": "Generator.prototype.[Symbol.iterator]"}

# path -> (routine, how it takes its arguments, kind of the result)
FUNCTIONS = {
    "Object": ("object_of", 1, None), "Array": ("array_called", PACKED, None), "Function": ("function_of", PACKED, None),
    "Promise": ("promise_called", 1, None), "Map": ("map_called", 0, None), "Set": ("set_called", 0, None),
    "Reflect.ownKeys": ("reflect_own_keys", 1, None), "Reflect.has": ("reflect_has", 2, "boolean"),
    "Reflect.get": ("reflect_get", PACKED, None), "Reflect.apply": ("reflect_apply", 3, None),
    "Reflect.construct": ("reflect_construct", PACKED, None),
    "Reflect.getPrototypeOf": ("reflect_prototype", 1, None),
    "Reflect.setPrototypeOf": ("reflect_set_prototype", 2, "boolean"), "Reflect.set": ("reflect_set", PACKED, "boolean"),
    "Reflect.defineProperty": ("reflect_define", 3, "boolean"),
    "Reflect.getOwnPropertyDescriptor": ("reflect_descriptor", 2, None),
    "Reflect.isExtensible": ("reflect_extensible", 1, "boolean"),
    "Reflect.preventExtensions": ("reflect_prevent", 1, "boolean"),
    "Reflect.deleteProperty": ("reflect_delete", 2, "boolean"),
    "String": ("global_string", PACKED, "string"), "Number": ("global_number", PACKED, "number"),
    "BigInt": ("bigint_called", 1, None), "BigInt.asIntN": ("bigint_as_int", 2, None),
    "BigInt.asUintN": ("bigint_as_uint", 2, None),
    "Boolean": ("global_boolean", 1, "boolean"), "parseInt": ("global_parse_int", 2, "number"),
    "parseFloat": ("global_parse_float", 1, "number"), "isNaN": ("global_is_nan", 1, "boolean"),
    "isFinite": ("global_is_finite", 1, "boolean"),
    "Number.parseInt": ("global_parse_int", 2, "number"), "Number.parseFloat": ("global_parse_float", 1, "number"),
    "Number.isNaN": ("number_is_nan", 1, "boolean"), "Number.isFinite": ("number_is_finite", 1, "boolean"),
    "Number.isInteger": ("number_is_integer", 1, "boolean"),
    "Number.isSafeInteger": ("number_is_safe_integer", 1, "boolean"),
    "String.fromCharCode": ("text_from_char_codes", PACKED, "string"),
    "String.fromCodePoint": ("text_from_code_points", PACKED, "string"),
    "Array.isArray": ("array_is_array", 1, "boolean"), "Array.from": ("array_from", 3, None),
    "Array.of": ("array_from_values", PACKED, None),
    "encodeURIComponent": ("encode_uri_component", 1, "string"), "encodeURI": ("encode_uri", 1, "string"),
    "decodeURIComponent": ("decode_uri_component", 1, "string"), "decodeURI": ("decode_uri", 1, "string"),
    "Math.random": ("math_random", 0, "number"),
    "Math.floor": ("math_floor", 1, "number"), "Math.ceil": ("math_ceil", 1, "number"),
    "Math.trunc": ("math_trunc", 1, "number"), "Math.round": ("math_round", 1, "number"),
    "Math.abs": ("math_abs", 1, "number"), "Math.sign": ("math_sign", 1, "number"),
    "Math.max": ("math_max", PACKED, "number"), "Math.min": ("math_min", PACKED, "number"),
    "Math.pow": ("math_pow", 2, "number"), "Math.sqrt": ("math_sqrt", 1, "number"),
    "Math.imul": ("math_imul", 2, "integer"), "Math.atan2": ("math_atan2", 2, "number"),
    **{"Math." + name: ("math_" + name, 1, "number") for name in (
        "fround", "exp", "expm1", "log", "log1p", "log2", "log10", "cbrt", "sin", "cos", "tan", "asin", "acos", "atan",
        "sinh", "cosh", "tanh", "asinh", "acosh", "atanh")},
    "Math.clz32": ("math_clz32", 1, "integer"),
    "Object.keys": ("object_keys", 1, None), "Object.values": ("object_values", 1, None),
    "Object.entries": ("object_entries", 1, None), "Object.getOwnPropertyNames": ("object_names", 1, None),
    "Object.assign": ("object_assign", PACKED, None), "Object.fromEntries": ("object_from_entries", 1, None),
    "Object.freeze": ("object_freeze", 1, None), "Object.isFrozen": ("object_is_frozen", 1, "boolean"),
    "Object.seal": ("object_seal", 1, None), "Object.isSealed": ("object_is_sealed", 1, "boolean"),
    "Object.preventExtensions": ("object_prevent_extensions", 1, None),
    "Object.isExtensible": ("object_is_extensible", 1, "boolean"), "Object.create": ("object_create", 2, None),
    "Object.getPrototypeOf": ("object_get_prototype_of", 1, None), "Object.is": ("object_is", 2, "boolean"),
    "Object.hasOwn": ("object_has_own", 2, "boolean"), "Object.defineProperty": ("object_define_property", 3, None),
    "Object.defineProperties": ("object_define_properties", 2, None),
    "Object.getOwnPropertyDescriptor": ("object_own_descriptor", 2, None),
    "Object.getOwnPropertyDescriptors": ("object_own_descriptors", 1, None),
    "Object.setPrototypeOf": ("object_set_prototype_of", 2, None),
    "Object.getOwnPropertySymbols": ("object_symbols", 1, None),
    "Symbol": ("global_symbol", 1, None), "Symbol.for": ("symbol_for", 1, None),
    "Symbol.keyFor": ("symbol_key_for", 1, None),
    "JSON.stringify": ("json_stringify", 3, None), "JSON.parse": ("json_parse", 2, None),
    "console.log": ("console_log", PACKED, "undefined"), "console.info": ("console_log", PACKED, "undefined"),
    "console.debug": ("console_log", PACKED, "undefined"), "console.error": ("console_error", PACKED, "undefined"),
    "console.warn": ("console_error", PACKED, "undefined"),
}

FUNCTIONS["pcc:system.seal"] = ("system_seal", 1, None)  # Only for the compiler, as the next one.
FUNCTIONS["pcc:system.common"] = ("system_common", 2, None)
FUNCTIONS["pcc:system.textOf"] = ("system_text", 2, "string")
FUNCTIONS["pcc:system.argumentBytes"] = ("system_arguments", 0, None)
FUNCTIONS["pcc:system.inspect"] = ("inspect_with", 2, "string")
FUNCTIONS["pcc:system.format"] = ("format_text", PACKED, "string")
FUNCTIONS["pcc:system.stylize"] = ("plain_style", 1, "string")
FUNCTIONS["pcc:system.runJobs"] = ("system_run_jobs", 0, None)
FUNCTIONS["pcc:system.atEnd"] = ("system_at_end", 1, None)
FUNCTIONS["pcc:system.context"] = ("system_context", 0, None)
FUNCTIONS["pcc:system.setContext"] = ("system_set_context", 1, None)
FUNCTIONS.update({
    "Promise.resolve": ("promise_resolve", 1, None), "Promise.reject": ("promise_reject", 1, None),
    "Promise.all": ("promise_all", 1, None), "Promise.allSettled": ("promise_all_settled", 1, None),
    "Promise.any": ("promise_any", 1, None), "Promise.race": ("promise_race", 1, None),
    "Promise.withResolvers": ("promise_with_resolvers", 0, None),
})

ARRAY_METHODS = {
    "push": ("array_push", PACKED, 1), "pop": ("array_pop", 0, 0), "shift": ("array_shift", 0, 0),
    "unshift": ("array_unshift", PACKED, 1), "slice": ("array_slice", 2, 2), "splice": ("array_splice", PACKED, 2),
    "concat": ("array_concat", PACKED, 1), "join": ("array_join", 1, 1), "toString": ("array_to_text", 0, 0),
    "reverse": ("array_reverse", 0, 0), "indexOf": ("array_index_of", 2, 1),
    "lastIndexOf": ("array_last_index_of", PACKED, 1), "includes": ("array_includes", 2, 1),
    "forEach": ("array_for_each", 2, 1), "map": ("array_map", 2, 1), "filter": ("array_filter", 2, 1),
    "some": ("array_some", 2, 1), "every": ("array_every", 2, 1), "find": ("array_find", 2, 1),
    "findIndex": ("find_first", 2, 1), "findLast": ("array_find_last", 2, 1), "findLastIndex": ("find_last", 2, 1),
    "reduce": ("array_reduce", PACKED, 1), "reduceRight": ("array_reduce_right", PACKED, 1),
    "copyWithin": ("array_copy_within", 3, 2),
    "fill": ("array_fill", 3, 1), "at": ("array_at", 1, 1), "flat": ("array_flat", 1, 0),
    "flatMap": ("array_flat_map", 2, 1), "values": ("array_values", 0, 0), "keys": ("array_keys", 0, 0),
    "entries": ("array_entries", 0, 0), "sort": ("array_sort", 1, 1), "toSorted": ("array_to_sorted", 1, 1),
    "toReversed": ("array_to_reversed", 0, 0), "with": ("array_with", 2, 2),
}
TEXT_METHODS = {
    "charAt": ("text_char_at", 1, 1), "charCodeAt": ("text_char_code_at", 1, 1),
    "codePointAt": ("text_code_point_at", 1, 1), "at": ("text_at", 1, 1), "indexOf": ("text_index_of", 2, 1),
    "lastIndexOf": ("text_last_index_of", 2, 1), "includes": ("text_includes", 2, 1),
    "startsWith": ("text_starts_with", 2, 1), "endsWith": ("text_ends_with", 2, 1), "slice": ("text_slice", 2, 2),
    "substring": ("text_substring", 2, 2), "substr": ("text_substr", 2, 2), "toUpperCase": ("text_to_upper", 0, 0),
    "toLowerCase": ("text_to_lower", 0, 0), "trim": ("text_trim", 0, 0), "trimStart": ("text_trim_start", 0, 0),
    "trimEnd": ("text_trim_end", 0, 0), "split": ("text_split", 2, 2), "concat": ("text_concat", PACKED, 1),
    "repeat": ("text_repeat", 1, 1), "padStart": ("text_pad_start", 2, 1), "padEnd": ("text_pad_end", 2, 1),
    "trimLeft": ("text_trim_start", 0, 0), "trimRight": ("text_trim_end", 0, 0),
    "match": ("text_match", 1, 1), "matchAll": ("text_match_all", 1, 1), "search": ("text_search", 1, 1),
    "replace": ("text_replace", 2, 2), "replaceAll": ("text_replace_all", 2, 2),
    "toString": ("text_value_of", 0, 0), "valueOf": ("text_value_of", 0, 0),
}
OBJECT_METHODS = {
    "hasOwnProperty": ("object_has_own_property", 1, 1), "toString": ("object_to_text", 0, 0),
    "valueOf": ("object_value_of", 0, 0), "isPrototypeOf": ("object_is_prototype_of", 1, 1),
    "propertyIsEnumerable": ("object_property_is_enumerable", 1, 1),
}
MAP_METHODS = {
    "get": ("map_get", 1, 1), "set": ("map_set", 2, 2), "has": ("map_has", 1, 1), "delete": ("map_delete", 1, 1),
    "clear": ("map_clear", 0, 0), "forEach": ("map_for_each", 2, 1), "keys": ("map_keys", 0, 0),
    "values": ("map_values", 0, 0), "entries": ("map_entries", 0, 0),
}
SET_METHODS = {name: item for name, item in MAP_METHODS.items() if name not in ("get", "set")}
SET_METHODS["add"] = ("set_add", 1, 1)

PROTOTYPES = {"array": "Array", "text": "String", "number": "Number", "boolean": "Boolean", "object": "Object",
              "function": "Function", "map": "Map", "set": "Set", "iterator": "Iterator",
              "generator": "Generator", "promise": "Promise", "symbol": "Symbol", "bigint": "BigInt"}
MEMBERS = {
    "array": {**OBJECT_METHODS, **ARRAY_METHODS}, "text": {**OBJECT_METHODS, **TEXT_METHODS},
    "number": {**OBJECT_METHODS, "toString": ("number_to_text", 1, 1), "valueOf": ("number_value_of", 0, 0),
               "toFixed": ("number_to_fixed", 1, 1)},
    "boolean": {**OBJECT_METHODS, "toString": ("boolean_to_text", 0, 0), "valueOf": ("boolean_value_of", 0, 0)},
    "object": OBJECT_METHODS,
    "function": {**OBJECT_METHODS, "call": ("function_call", PACKED, 1), "apply": ("function_apply", 2, 2),
                 "bind": ("function_bind", PACKED, 1), "toString": ("function_to_text", 0, 0)},
    "map": {**OBJECT_METHODS, **MAP_METHODS}, "set": {**OBJECT_METHODS, **SET_METHODS},
    "iterator": {**OBJECT_METHODS, "next": ("iterator_next", 0, 0)},
    "generator": {**OBJECT_METHODS, "next": ("generator_next", 1, 1), "return": ("generator_return", 1, 1),
                  "throw": ("generator_throw", 1, 1)},
    "promise": {**OBJECT_METHODS, "then": ("promise_then", 2, 2), "catch": ("promise_catch", 1, 1),
                "finally": ("promise_finally", 1, 1)},
    "symbol": {**OBJECT_METHODS, "toString": ("symbol_to_text", 0, 0), "valueOf": ("symbol_value_of", 0, 0)},
    "bigint": {**OBJECT_METHODS, "toString": ("bigint_to_string", 1, 0), "valueOf": ("bigint_value_of", 0, 0)},
}

# The names that JavaScript defines on each prototype, with those that only V8 or old programs use.
OBJECT_NAMES = """constructor __defineGetter__ __defineSetter__ hasOwnProperty __lookupGetter__ __lookupSetter__
isPrototypeOf propertyIsEnumerable toString valueOf __proto__ toLocaleString""".split()
STANDARD_MEMBERS = {
    "array": OBJECT_NAMES + """at concat copyWithin fill find findIndex findLast findLastIndex lastIndexOf pop push
reverse shift unshift slice sort splice includes indexOf join keys entries values forEach filter flat flatMap map every
some reduce reduceRight toReversed toSorted toSpliced with""".split(),
    "text": OBJECT_NAMES + """anchor at big blink bold charAt charCodeAt codePointAt concat endsWith fontcolor fontsize
fixed includes indexOf italics lastIndexOf link localeCompare match matchAll normalize padEnd padStart repeat replace
replaceAll search slice small split strike sub substr substring sup startsWith trim trimStart trimLeft trimEnd trimRight
toLocaleLowerCase toLocaleUpperCase toLowerCase toUpperCase isWellFormed toWellFormed""".split(),
    "number": OBJECT_NAMES + "toExponential toFixed toPrecision".split(),
    "boolean": OBJECT_NAMES,
    "object": OBJECT_NAMES,
    "function": OBJECT_NAMES + "apply bind call arguments caller prototype".split(),
    "map": OBJECT_NAMES + "get set has delete clear entries forEach keys size values".split(),
    "set": OBJECT_NAMES + """has add delete clear entries forEach size values keys union intersection difference
symmetricDifference isSubsetOf isSupersetOf isDisjointFrom""".split(),
    "iterator": OBJECT_NAMES + """next map filter take drop flatMap reduce toArray forEach some every
find""".split(),
}
STANDARD_MEMBERS["promise"] = OBJECT_NAMES + ["then", "catch", "finally"]
STANDARD_MEMBERS["bigint"] = OBJECT_NAMES
STANDARD_MEMBERS["symbol"] = OBJECT_NAMES + ["description"]
STANDARD_MEMBERS["generator"] = STANDARD_MEMBERS["iterator"] + ["return", "throw"]

# Methods that no object of the runtime has. A program that uses one must define it itself.
IN_TYPED_ARRAYS = frozenset(("copyWithin", "toReversed", "toSorted", "with"))
MISSING_MEMBERS = frozenset(name for kind, names in STANDARD_MEMBERS.items() for name in names) - frozenset(
    name for members in MEMBERS.values() for name in members) - {"constructor", "prototype", "size", "return",
                                                                 "description"} - IN_TYPED_ARRAYS

CLASSES = ("Error", "TypeError", "RangeError", "SyntaxError", "ReferenceError", "EvalError", "URIError", "AggregateError",
           "RegExp", "Date", "ArrayBuffer", "DataView", "Int8Array", "Uint8Array", "Uint8ClampedArray", "Int16Array",
           "Uint16Array", "Int32Array", "Uint32Array", "Float32Array", "Float64Array", "BigInt64Array", "BigUint64Array",
           "WeakMap", "WeakSet", "Proxy")
# How a class of the library differs: 1 for Error, 2 for Date, 4 if it needs `new`. Typed arrays are 3.
CLASS_KINDS = {"Error": 1, "Date": 2, "ArrayBuffer": 4, "DataView": 4, "WeakMap": 4, "WeakSet": 4,
               "Proxy": 4}
CONSTRUCTORS = {"Array": "new_array_object", "Map": "new_map", "Set": "new_set", "Promise": "new_promise_object",
                "Function": "new_function", "BigInt": "new_bigint"}
WRAPPERS = ("String", "Number", "Boolean", "Symbol", "BigInt")  # No program can make an object of these.
INSTANCES = {"Array": "is_array_object", "Map": "is_map", "Set": "is_set", "Object": "has_object_prototype",
             "Function": "is_function_object", "Promise": "is_promise"}
# What the names of the standard library have in Node.js 22, apart from `name`, `length` and `prototype`.
STATIC_MEMBERS = {
    "Object": """assign getOwnPropertyDescriptor getOwnPropertyDescriptors getOwnPropertyNames
getOwnPropertySymbols hasOwn is preventExtensions seal create defineProperties defineProperty freeze
getPrototypeOf setPrototypeOf isExtensible isFrozen isSealed keys entries fromEntries values groupBy""".split(),
    "Array": """isArray from of fromAsync""".split(),
    "String": """fromCharCode fromCodePoint raw""".split(),
    "Number": """isFinite isInteger isNaN isSafeInteger parseFloat parseInt MAX_VALUE MIN_VALUE NaN
NEGATIVE_INFINITY POSITIVE_INFINITY MAX_SAFE_INTEGER MIN_SAFE_INTEGER EPSILON""".split(),
    "Boolean": """""".split(),
    "Function": """""".split(),
    "Symbol": """for keyFor asyncIterator hasInstance isConcatSpreadable iterator match matchAll replace search
species split toPrimitive toStringTag unscopables dispose asyncDispose""".split(),
    "Promise": """all allSettled any race resolve reject withResolvers""".split(),
    "Map": """groupBy""".split(),
    "Set": """""".split(),
    "RegExp": """input lastMatch lastParen leftContext rightContext""".split(),
    "Error": """captureStackTrace prepareStackTrace stackTraceLimit""".split(),
    "Date": """now parse UTC""".split(),
    "Math": """abs acos acosh asin asinh atan atanh atan2 ceil cbrt expm1 clz32 cos cosh exp floor fround hypot
imul log log1p log2 log10 max min pow random round sign sin sinh sqrt tan tanh trunc E LN10 LN2 LOG10E LOG2E PI
SQRT1_2 SQRT2""".split(),
    "BigInt": """asUintN asIntN""".split(),
    "JSON": """parse stringify rawJSON isRawJSON""".split(),
    "Reflect": """defineProperty deleteProperty apply construct get getOwnPropertyDescriptor getPrototypeOf has
isExtensible ownKeys preventExtensions set setPrototypeOf""".split(),
    "console": """log info debug warn error dir time timeEnd timeLog trace assert clear count countReset group
groupEnd table dirxml groupCollapsed Console profile profileEnd timeStamp context createTask""".split(),
}
# The names of all members of the standard library.
STANDARD_NAMES = frozenset(name for table in (STANDARD_MEMBERS, STATIC_MEMBERS) for names in table.values()
                           for name in names)
# The value of `Symbol.toStringTag` in objects of the standard library.
TAGS = {"Math": "Math", "JSON": "JSON", "Reflect": "Reflect", "console": "console", "Promise.prototype": "Promise",
        "Map.prototype": "Map", "Set.prototype": "Set", "Symbol.prototype": "Symbol",
        "BigInt.prototype": "BigInt"}
# The members of classes that are written in TypeScript.
CLASS_MEMBERS = {"Error": ("captureStackTrace", "stackTraceLimit", "prepareStackTrace"), "Date": ("now", "parse", "UTC")}
# Objects that are no functions, and functions. A program can use them as values.
OBJECTS = ("Math", "JSON", "console", "Reflect")
VALUE_FUNCTIONS = ("Object", "Array", "String", "Number", "Boolean", "Function", "Symbol", "Promise", "Map", "Set",
                   "BigInt")
NAMESPACES = ("Math", "Object", "Number", "String", "Array", "console", "JSON", "Reflect", "Symbol", "Promise",
              "Map", "Set", "Date", "Boolean", "Function", "BigInt", "globalThis", "process")
# Names that Node.js 22 gives every program and that this library does not have. Sources of a project can, see
# `modules.global_names`.
HOST = frozenset("""AbortController AbortSignal ArrayBuffer Atomics BigInt BigInt64Array BigUint64Array Blob
BroadcastChannel Buffer ByteLengthQueuingStrategy CompressionStream CountQueuingStrategy Crypto CryptoKey CustomEvent
DOMException DataView DecompressionStream Event EventTarget File FinalizationRegistry Float32Array Float64Array FormData
Headers Int16Array Int32Array Int8Array Intl Iterator MessageChannel MessageEvent MessagePort Navigator Performance
PerformanceEntry PerformanceMark PerformanceMeasure PerformanceObserver Proxy ReadableStream Request Response
SharedArrayBuffer SubtleCrypto TextDecoder TextDecoderStream TextEncoder TextEncoderStream TransformStream URL
URLSearchParams Uint16Array Uint32Array Uint8Array Uint8ClampedArray WeakMap WeakRef WeakSet WebAssembly WebSocket
WritableStream atob btoa clearImmediate clearInterval clearTimeout crypto decodeURI decodeURIComponent encodeURI
encodeURIComponent escape eval fetch global navigator performance process queueMicrotask setImmediate setInterval
setTimeout structuredClone unescape""".split())
KNOWN = NAMESPACES + CLASSES + ("parseInt", "parseFloat", "isNaN", "isFinite", "encodeURIComponent",
                              "encodeURI", "decodeURIComponent", "decodeURI", "NaN", "Infinity")


def function(path):
    """(routine, how it takes its arguments, `length`) of a function, or of a method as Array.prototype.map, or None."""
    if path == "Function.prototype.[Symbol.hasInstance]":
        return "ordinary_instance", 1, 1
    if path in ITERATION.values() and path.endswith("]"):
        return "text_iterator" if path.startswith("String") else "iterator_self", 0, 0
    names = path.split(".")
    if len(names) == 3 and names[1] == "prototype":
        for kind, prototype in PROTOTYPES.items():
            if prototype == names[0]:
                return MEMBERS[kind].get(names[2])
    if path not in FUNCTIONS:
        return None
    routine, kind, _ = FUNCTIONS[path]
    return routine, kind, 1 if kind == PACKED else kind
