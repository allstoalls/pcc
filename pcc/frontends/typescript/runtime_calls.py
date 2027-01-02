"""Routines of the runtime: calls, constructors, private names and inheritance."""

SOURCE = r'''
function check_object(value, key, source) {
  // Before a pattern takes the value apart. The key is the first one, or MISSING if it is no fixed name.
  if (value !== undefined && value !== null) return undefined
  const text = to_text(value)
  if (source === undefined && key !== MISSING) return get(value, key)
  const part = key === MISSING ? "" : join4("property '", key_name(key), "' of ", "")
  type_error(concat(join4("Cannot destructure ", part, "'", source === MISSING ? brief(value) : source),
    join4("' as it is ", text, ".", "")))
}

function private_holder(object, key) {
  // The object in the chain of prototypes that holds a private name, or undefined.
  let holder = $is(object, CLASS) || $is(object, FUNCTION) ? object[3] : object
  while ($is(holder, OBJECT)) {
    if (find(holder[1], holder[2] * 2, key) >= 0) return holder
    holder = holder[0]
  }
  return undefined
}

function no_private(start, key, end) {
  type_error(join4(start, private_name($special_payload(key)), end, " an object whose class did not declare it"))
}

function get_private(object, key) {
  const holder = private_holder(object, key)
  if (holder === undefined) no_private("Cannot read private member ", key, " from")
  return property_get_plain(own_entry(holder, key), object)
}

function set_private(object, key, value) {
  const holder = private_holder(object, key)
  if (holder === undefined) no_private("Cannot write private member ", key, " to")
  const at = find(holder[1], holder[2] * 2, key)
  const old = holder[1][at]
  if ($is(old, PROPERTY)) if (old[2] & 2) {
    if (old[1] === undefined)
      type_error(join4("'", private_name($special_payload(key)), "' was defined without a setter", ""))
    call1(old[1], object, value)
    return undefined
  }
  if (holder[4] & 1 && !$is(old, PROPERTY)) type_error("Private method is not writable")
  if ($is(old, PROPERTY)) old[0] = value
  else holder[1][at] = value
  return undefined
}

function has_private(object, key) {
  if (!is_object(object)) type_error(join4("Cannot use 'in' operator to search for '",
    private_name($special_payload(key)), "' in ", to_text(object)))
  return private_holder(object, key) !== undefined
}

function argument(values, index) {
  return $below(index, values.length) ? values[index] : undefined
}

function arguments_object(values, iterator) {
  // CreateUnmappedArgumentsObject. Indexed properties have no aliases to
  // parameter storage and writing them never changes the length property.
  const object = new_object(OBJECT_PROTOTYPE)
  object[4] = 8
  for (let i = 0; i < values.length; i++) define(object, i, values[i])
  define_hidden(object, $key("length"), values.length)
  define_hidden(object, $symbol(0), iterator)
  const denied = $make(FUNCTION, $code((self) => {
    type_error("'caller', 'callee', and 'arguments' properties may not be accessed on strict mode functions or the arguments objects for calls to them")
  }), 0, 0, undefined)
  define_getter(object, $key("callee"), denied, denied, 1)
  return object
}

function call0(f, self) {
  const kind = f[1]
  if (kind === 0) return $call(f[0], self)
  if (kind === 1) return $call(f[0], self, undefined)
  if (kind === 2) return $call(f[0], self, undefined, undefined)
  if (kind === 3) return $call(f[0], self, undefined, undefined, undefined)
  return $call(f[0], self, $new_array(0, undefined))
}

function call1(f, self, a) {
  const kind = f[1]
  if (kind === 1) return $call(f[0], self, a)
  if (kind === 0) return $call(f[0], self)
  if (kind === 2) return $call(f[0], self, a, undefined)
  if (kind === 3) return $call(f[0], self, a, undefined, undefined)
  return $call(f[0], self, $new_array(1, a))
}

function call2(f, self, a, b) {
  const kind = f[1]
  if (kind === 2) return $call(f[0], self, a, b)
  if (kind === 1) return $call(f[0], self, a)
  if (kind === 0) return $call(f[0], self)
  if (kind === 3) return $call(f[0], self, a, b, undefined)
  return $call(f[0], self, [a, b])
}

function call3(f, self, a, b, c) {
  const kind = f[1]
  if (kind === 1) return $call(f[0], self, a)
  if (kind === 2) return $call(f[0], self, a, b)
  if (kind === 3) return $call(f[0], self, a, b, c)
  if (kind === 0) return $call(f[0], self)
  return $call(f[0], self, [a, b, c])
}

function call_packed(f, self, values) {
  const kind = f[1]
  if (kind === PACKED) return $call(f[0], self, values)
  if (kind === 0) return $call(f[0], self)
  if (kind === 1) return $call(f[0], self, argument(values, 0))
  if (kind === 2) return $call(f[0], self, argument(values, 0), argument(values, 1))
  return $call(f[0], self, argument(values, 0), argument(values, 1), argument(values, 2))
}

function is_library(f) {
  // Whether a value is a function of the standard library with members, such as Object.
  if (!$is(f, FUNCTION)) return 0
  return f[3] === undefined ? 0 : f[3][4] >> 5 & 1
}

function build(f, values) {
  const made = own_entry(f[3], BUILD)
  if (text_equal(function_name(name_index(f[2])), "Symbol")) type_error("Symbol is not a constructor")
  if (made === MISSING) unsupported(join4("builtin: 'new ", function_name(name_index(f[2])), "'", ""))
  return $call(made[0], values)
}

function need_callable_class(f) {
  // The classes of errors and RegExp are also functions.
  if (f[3] !== undefined) {
    if (f[3][4] & 512) return undefined
    if (f[3][4] & 32768) type_error(join4("Constructor ", function_name(name_index(f[2])), " requires 'new'", ""))
    if (f[3][4] & 2048) unsupported("builtin: Date without 'new'")
  }
  type_error(join4("Class constructor ", function_name(name_index(f[2])), " cannot be invoked without 'new'", ""))
}

function class_call0(f) {
  need_callable_class(f)
  return construct0(f)
}

function class_call1(f, a) {
  need_callable_class(f)
  return construct1(f, a)
}

function class_call2(f, a, b) {
  need_callable_class(f)
  return construct2(f, a, b)
}

function class_call3(f, a, b, c) {
  need_callable_class(f)
  return construct3(f, a, b, c)
}

function class_call_packed(f, values) {
  need_callable_class(f)
  return construct_packed(f, values)
}

function mark_class(f, kind) {
  // A class of the standard library: 1 for Error, 2 for Date, 3 for typed arrays, 4 for others that need `new`. All errors inherit the mark of the prototype of Error.
  const statics = properties_of(f)
  statics[4] = statics[4] | (kind === 2 ? 2048 : kind === 3 ? 36864 : kind === 4 ? 32768 : 512)
  if (kind === 1) f[4][4] = f[4][4] | 1024
  return undefined
}

function construct0(f) {
  if (is_library(f)) return build(f, $new_array(0, undefined))
  const self = new_object(instance_prototype(f))
  return constructed(call0(f, self), self)
}

function construct1(f, a) {
  if (is_library(f)) return build(f, [a])
  const self = new_object(instance_prototype(f))
  return constructed(call1(f, self, a), self)
}

function construct2(f, a, b) {
  if (is_library(f)) return build(f, [a, b])
  const self = new_object(instance_prototype(f))
  return constructed(call2(f, self, a, b), self)
}

function construct3(f, a, b, c) {
  if (is_library(f)) return build(f, [a, b, c])
  const self = new_object(instance_prototype(f))
  return constructed(call3(f, self, a, b, c), self)
}

function construct_packed(f, values) {
  if (is_library(f)) return build(f, values)
  const self = new_object(instance_prototype(f))
  return constructed(call_packed(f, self, values), self)
}

function constructed(result, self) {
  return is_object(result) ? result : self
}

function no_other_object(result) {
  if (is_object(result)) unsupported("constructor-result: 'super' of a constructor that returns an object")
  return undefined
}

function instance_prototype(f) {
  const prototype = $is(f, CLASS) ? f[4] : function_prototype(f)
  if ($is(prototype, OBJECT)) return prototype
  if (is_object(prototype)) unsupported("prototype: new objects whose prototype is an array, a function or a Proxy")
  return OBJECT_PROTOTYPE
}

function constructs(f) {
  // Whether `new` works with a function that is no class.
  if (is_library(f)) return 1
  if (f[1] === PACKED && f[3] !== undefined) if (own_entry(f[3], NAME) !== MISSING)
    unsupported("function-constructor: 'new' with the result of 'bind'")
  return function_constructs(name_index(f[2]))
}

function function_prototype(f) {
  // The property `prototype` of a function, which is made when the program first asks for it.
  const key = $key("prototype")
  if (f[3] !== undefined) {
    const entry = own_entry(f[3], key)
    if (entry !== MISSING) return property_get_plain(entry, f)
  }
  if (!function_constructs(name_index(f[2]))) return undefined
  const prototype = new_object(OBJECT_PROTOTYPE)
  insert(prototype, NAME, $make(PROPERTY, f[2], undefined, 1))
  if (constructor_key !== MISSING) insert(prototype, constructor_key, $make(PROPERTY, f, undefined, 1))
  insert(properties_of(f), key, $make(PROPERTY, prototype, undefined, 9))
  return prototype
}

function not_constructor(value, name) {
  type_error(concat(name, " is not a constructor"))
}

function check_parent(value) {
  if ($is(value, CLASS)) return value
  if (is_library(value)) unsupported(concat("class-parent: a class that extends ", function_name(name_index(value[2]))))
  if ($is(value, FUNCTION)) if (constructs(value)) {
    const prototype = function_prototype(value)
    if ($is(prototype, OBJECT) || prototype === null) return value
    type_error(concat("Class extends value does not have valid prototype property ", to_text(prototype)))
  }
  if (value === null) unsupported("class-parent: a parent that is no class")
  type_error(join4("Class extends value ", $is(value, OBJECT) ? outline(value) : to_text(value),
    " is not a constructor or null", ""))
}

function need_function(value) {
  if ($is(value, FUNCTION)) return undefined
  type_error(concat(brief(value), " is not a function"))
}

function brief(value) {
  // A value in a message.
  if ($is_text(value)) return concat(concat('string "', value), '"')
  if (value === undefined || is_object(value)) return type_name(value)
  return concat(concat(type_name(value), " "), to_text(value))
}

function instance_of(value, f) {
  if ($mentions(2)) if (is_object(f)) {
    const method = get(f, $symbol(2))
    if (!is_nothing(method)) return truthy(call1(method, f, value))
  }
  return ordinary_instance(f, value) === true
}

function ordinary_instance(f, value) {
  return has_instance(value, f) ? true : false
}

function has_instance(value, f) {
  let prototype = undefined
  if ($is(f, CLASS)) prototype = f[4]
  else if ($is(f, FUNCTION)) {
    if (is_library(f)) {
      const test = own_entry(f[3], TEST)
      return test === MISSING ? 0 : $call(test[0], value)
    }
    if (!is_object(value)) return 0
    if (f[3] !== undefined) if (own_entry(f[3], NAME) !== MISSING) return instance_of(value, own_entry(f[3], NAME))
    prototype = function_prototype(f)
    if (!$is(prototype, OBJECT)) type_error(join4("Function has non-object prototype '", to_text(prototype),
      "' in instanceof check", ""))
  } else {
    type_error(is_object(f) ? "Right-hand side of 'instanceof' is not callable" :
      "Right-hand side of 'instanceof' is not an object")
  }
  if ($proxies()) if ($is(value, PROXY)) return proxy_inherits(value, prototype)
  let holder = undefined
  if ($is(value, OBJECT)) holder = value[0]
  else if ($is(value, FUNCTION)) if (value[3] !== undefined) holder = value[3][0]
  while ($is(holder, OBJECT)) {
    if ($identical(holder, prototype)) return 1
    holder = holder[0]
  }
  return 0
}

function super_get(parent, key, self) {
  const prototype = $is(parent, CLASS) ? parent[4] : function_prototype(parent)
  return prototype === null ? undefined : object_get(prototype, key, self)
}

function super_static(parent, key, self) {
  return function_get(parent, key, self)
}
'''
