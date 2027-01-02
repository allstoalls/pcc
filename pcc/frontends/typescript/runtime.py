"""Finds the source of a routine or class of the runtime by its name, and parses it when a program needs it."""
from . import (
    runtime_arrays, runtime_async, runtime_bigints, runtime_calls, runtime_inspect, runtime_iteration, runtime_json, runtime_library, runtime_maps,
    runtime_dates, runtime_numbers, runtime_objects, runtime_promises, runtime_regexp_match, runtime_strings,
    runtime_system, runtime_values,
    runtime_proxies, runtime_views, runtime_weak,
)
from .resolution_statements import resolve
from .statements import parse_source

MODULES = {
    "values": runtime_values, "numbers": runtime_numbers, "strings": runtime_strings, "objects": runtime_objects,
    "calls": runtime_calls, "iteration": runtime_iteration, "arrays": runtime_arrays, "maps": runtime_maps,
    "library": runtime_library, "inspect": runtime_inspect, "json": runtime_json,
    "promises": runtime_promises, "matching": runtime_regexp_match, "dates": runtime_dates, "views": runtime_views,
    "weak": runtime_weak, "proxies": runtime_proxies, "bigints": runtime_bigints, "async": runtime_async, "system": runtime_system,
}
# Routines that `lowering` makes from the names in the program, and its global variables.
GENERATED = ("key_text", "known_key", "function_places", "source_text", "function_name", "function_kind", "function_constructs", "private_name", "constructor_key", "array_member", "text_member",
             "number_member", "boolean_member", "object_member", "function_member", "map_member", "set_member",
             "iterator_member", "generator_member", "promise_member", "symbol_member", "bigint_member", "identity_counter",
             "job_queue", "global_object", "symbol_registry", "random_state", "end_calls")

ERROR = '''
class Error {
  constructor(message, options) {
    $add_stack(this)
    if (message !== undefined) Object.defineProperty(this, "message", { value: String(message), writable: true, configurable: true })
    if (options !== undefined && options !== null && "cause" in options)
      Object.defineProperty(this, "cause", { value: options.cause, writable: true, configurable: true })
  }
  static stackTraceLimit = 0
  static captureStackTrace(target, above) { $capture_stack(target) }
  toString() { return $error_text(this) }
  get message() { return "" }
  set message(value) { Object.defineProperty(this, "message", { value, writable: true, enumerable: true, configurable: true }) }
  get name() { return "Error" }
  set name(value) { Object.defineProperty(this, "name", { value, writable: true, enumerable: true, configurable: true }) }
}
'''
AGGREGATE = '''
class AggregateError extends Error {
  constructor(errors, message, options) {
    super(message, options)
    Object.defineProperty(this, "errors", { value: [...errors], writable: true, configurable: true })
  }
  get name() { return "AggregateError" }
  set name(value) { Object.defineProperty(this, "name", { value, writable: true, enumerable: true, configurable: true }) }
}
'''
# What `Error.prepareStackTrace` gets. Programs keep no list of their calls, so nothing is known about one.
CALL_SITE = '''
class CallSite {
  getThis() { return undefined }
  getTypeName() { return null }
  getFunction() { return undefined }
  getFunctionName() { return null }
  getMethodName() { return null }
  getFileName() { return undefined }
  getLineNumber() { return null }
  getColumnNumber() { return null }
  getEvalOrigin() { return undefined }
  getScriptNameOrSourceURL() { return undefined }
  getPromiseIndex() { return null }
  isToplevel() { return false }
  isEval() { return false }
  isNative() { return false }
  isConstructor() { return false }
  isAsync() { return false }
  isPromiseAll() { return false }
  toString() { return "<anonymous>" }
}
'''
DERIVED = '''
class NAME extends Error {
  get name() { return "NAME" }
  set name(value) { Object.defineProperty(this, "name", { value, writable: true, enumerable: true, configurable: true }) }
}
'''


def index_routines():
    """name -> (file, source of the routine). A routine starts with `function` at the start of a line."""
    found = {}
    for file, module in MODULES.items():
        for part in module.SOURCE.split("\nfunction ")[1:]:
            found[part[:part.index("(")]] = (f"<{file}>", "function " + part)
    return found


ROUTINES = index_routines()
PARSED = {}


def routine(name):
    """The resolved Function of a routine."""
    if name not in PARSED:
        file, text = ROUTINES[name]
        module = resolve(parse_source(text, file))
        PARSED[name] = module.statements[0].functions[0][1]
    return PARSED[name]


def class_source(name):
    if name == "RegExp":
        from .runtime_regexp import SOURCE

        return SOURCE
    if name == "Date":
        return runtime_dates.CLASS
    if name in runtime_views.KINDS or name in ("TypedArray", "ArrayBuffer", "DataView"):
        return runtime_views.class_source(name)
    if name in runtime_async.CLASSES:
        return runtime_async.CLASSES[name]
    if name in runtime_weak.CLASSES:
        return runtime_weak.CLASSES[name]
    if name in runtime_proxies.CLASSES:
        return runtime_proxies.CLASSES[name]
    if name == "CallSite":
        return CALL_SITE
    if name == "AggregateError":
        return AGGREGATE
    return ERROR if name == "Error" else DERIVED.replace("NAME", name)
