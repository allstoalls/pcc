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

function construct0(f) {
  const self = new_object(f[4])
  call0(f, self)
  return self
}

function construct1(f, a) {
  const self = new_object(f[4])
  call1(f, self, a)
  return self
}

function construct2(f, a, b) {
  const self = new_object(f[4])
  call2(f, self, a, b)
  return self
}

function construct3(f, a, b, c) {
  const self = new_object(f[4])
  call3(f, self, a, b, c)
  return self
}

function construct_packed(f, values) {
  const self = new_object(f[4])
  call_packed(f, self, values)
  return self
}

function not_constructor(value, name) {
  if ($is(value, FUNCTION)) unsupported("function-constructor: 'new' with a function that is no class")
  type_error(concat(name, " is not a constructor"))
}

function check_parent(value) {
  if ($is(value, CLASS)) return value
  if ($is(value, FUNCTION) || value === null) unsupported("class-parent: a parent that is no class")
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
  if (!$is(f, CLASS)) {
    if ($is(f, FUNCTION)) {
      if (!is_object(value)) return 0
      unsupported("function-constructor: 'instanceof' with a function that is no class")
    }
    type_error(is_object(f) ? "Right-hand side of 'instanceof' is not callable" :
      "Right-hand side of 'instanceof' is not an object")
  }
  if (!$is(value, OBJECT)) return 0
  let holder = value[0]
  while ($is(holder, OBJECT)) {
    if ($identical(holder, f[4])) return 1
    holder = holder[0]
  }
  return 0
}

function super_get(parent, key, self) {
  return object_get(parent[4], key, self)
}

function super_static(parent, key, self) {
  return function_get(parent, key, self)
}
'''
