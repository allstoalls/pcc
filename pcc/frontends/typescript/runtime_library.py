"""Routines of the runtime: strings, Object, Math, Number, functions and the console.

A routine for a method or function of the standard library takes `this` first.
"""

SOURCE = r'''
function global_string(self, values) {
  if (values.length === 0) return ""
  if (is_symbol(values[0])) return symbol_name(values[0])
  return to_text(values[0])
}

function global_number(self, values) {
  if (values.length === 0) return 0
  if ($bigints()) {
    const found = to_numeric(values[0])
    return $is(found, BIGINT) ? bigint_to_number(found) : found
  }
  return to_number(values[0])
}

function global_boolean(self, value) {
  return truthy(value) ? true : false
}

function boolean_to_text(self) {
  if (self !== true && self !== false) type_error("Boolean.prototype.toString requires that 'this' be a Boolean")
  return to_text(self)
}

function boolean_value_of(self) {
  if (self !== true && self !== false) type_error("Boolean.prototype.valueOf requires that 'this' be a Boolean")
  return self
}

function is_finite_number(value) {
  if ($is_integer(value)) return 1
  return $is_float(value) && $float_less(float_size(value), INFINITY)
}

function global_is_nan(self, value) {
  return number_is_nan(self, to_number(value))
}

function global_is_finite(self, value) {
  return is_finite_number(to_number(value)) ? true : false
}

function number_is_nan(self, value) {
  return $is_float(value) && !$float_equal(value, value) ? true : false
}

function number_is_finite(self, value) {
  return is_finite_number(value) ? true : false
}

function number_is_integer(self, value) {
  if ($is_integer(value)) return true
  if (!is_finite_number(value)) return false
  // Beyond 2**53 every number is integral.
  return $float_less(float_size(value), $float(9007199254740992)) && !$float_equal(value, $float(0)) ? false : true
}

function number_is_safe_integer(self, value) {
  return $is_integer(value) || $is_float(value) && $float_equal(value, $float(0)) ? true : false
}

function math_floor(self, value) {
  const found = to_number(value)
  if ($is_integer(found) || !$float_less(float_size(found), $float(9007199254740992))) return found
  if ($float_equal(found, $float(0))) return found
  const whole = $integer_of_float(found)
  return $float_less(found, $float_of_integer(whole)) ? whole - 1 : whole
}

function math_ceil(self, value) {
  const found = to_number(value)
  return $is_integer(found) ? found : negate(math_floor(undefined, negate(found)))
}

function math_trunc(self, value) {
  const found = to_number(value)
  if ($is_integer(found)) return found
  return $float_less(found, $float(0)) ? math_ceil(undefined, found) : math_floor(undefined, found)
}

function math_round(self, value) {
  const found = to_number(value)
  if ($is_integer(found) || !$float_less(float_size(found), $float(9007199254740992))) return found
  const low = math_floor(undefined, found)
  if (!$is_integer(low)) return low
  const rounded = $float_less($float_subtract(found, $float_of_integer(low)), $float(0.5)) ? low : low + 1
  return rounded === 0 && $float_less(found, $float(0)) ? MINUS_ZERO : rounded
}

function math_sqrt(self, value) {
  return number($float_sqrt(as_float(to_number(value))))
}

function math_atan2(self, y, x) {
  const height = as_float(to_number(y))
  return number($float_atan2(height, as_float(to_number(x))))
}

function math_abs(self, value) {
  const found = to_number(value)
  if ($is_integer(found)) return found < 0 ? -found : found
  return number(float_size(found))
}

function math_sign(self, value) {
  const found = to_number(value)
  if ($is_integer(found)) return found < 0 ? -1 : found > 0
  if ($float_less($float(0), found)) return 1
  return $float_less(found, $float(0)) ? -1 : found
}

function extreme(values, start, sign) {
  let found = start
  for (let i = 0; i < values.length; i++) {
    const value = to_number(values[i])
    if (number_is_nan(undefined, value) === true) found = value
    if (number_is_nan(undefined, found) === false) {
      const order = compare(value, found)
      if (order === sign) found = value
      // Of two zeros the negative one is smaller.
      if (order === 0) if (sign < 0 ? $is_float(value) : $is_float(found)) found = value
    }
  }
  return found
}

function math_max(self, values) {
  return extreme(values, MINUS_INFINITY, 1)
}

function math_min(self, values) {
  return extreme(values, INFINITY, -1)
}

function math_pow(self, a, b) {
  return power(a, b)
}

function math_imul(self, a, b) {
  const left = to_int32(a)
  return signed32(left * to_int32(b))
}

function math_clz32(self, value) {
  return 32 - bit_length(to_int32(value) & 4294967295)
}

function need_object(value) {
  if (value === undefined || value === null) type_error("Cannot convert undefined or null to object")
  return undefined
}

function enumerable(object, entry) {
  return $is(entry, PROPERTY) ? !(entry[2] & 1) : !(object[4] & 1)
}

function visit_own(value, kind) {
  // The own enumerable properties: 0 their names, 1 their values, 2 pairs, 3 all names, 4 their keys.
  need_object(value)
  if ($proxies()) if ($is(value, PROXY)) return visit_proxy(value, kind)
  const members = $is(value, OBJECT) ? value : $is(value, FUNCTION) ? value[3] : undefined
  if (members !== undefined) if (members[4] & 32) if (kind === 3 || members[4] & 256)
    unsupported("builtin: the names in an object of the standard library")
  const found = new_list()
  const tag = $tag_of(value)
  if (tag === OBJECT) if (value[4] & 4096) {
    const view = value[1][1]
    for (let i = 0; i < view[2]; i++) append(found, visited(i, view_get(view, i), kind))
  }
  if (tag === ARRAY) {
    for (let i = 0; i < value[1]; i++) if (has_element(value, i)) append(found, visited(i, value[0][i], kind))
    if (kind === 3) append(found, "length")
  }
  if (tag === TEXT) {
    for (let i = 0; i < value.length / 2; i++) append(found, visited(i, slice_text(value, i, i + 1), kind))
    if (kind === 3) append(found, "length")
  }
  const callable = tag === FUNCTION || tag === CLASS
  if (kind === 3 && callable) {
    append(found, "length")
    append(found, "name")
    if (own_property(value, $key("prototype")) !== MISSING) append(found, "prototype")
  }
  const object = tag === OBJECT ? value : tag === ARRAY ? value[2] : callable ? value[3] : undefined
  if (object === undefined) return found
  let i = 0
  while (i < object[2]) {
    const key = object[1][i * 2]
    const entry = object[1][i * 2 + 1]
    if (key === NAME && kind === 3 && tag === OBJECT) append(found, "constructor")
    const linked = key === constructor_key && own_entry(object, NAME) !== MISSING
    const first = kind === 3 && callable && (key === $key("length") || key === $key("name") || key === $key("prototype"))
    if (is_name(key) && (kind === 3 ? !linked && !first : enumerable(object, entry)))
      append(found, visited(key, kind === 1 || kind === 2 ? property_get_plain(entry, value) : undefined, kind))
    i = i + 1
  }
  return found
}

function visited(key, value, kind) {
  if (kind === 1) return value
  return kind === 2 ? array_of([key_name(key), value]) : kind === 4 ? key : key_name(key)
}

function object_keys(self, value) {
  return visit_own(value, 0)
}

function object_values(self, value) {
  return visit_own(value, 1)
}

function object_entries(self, value) {
  return visit_own(value, 2)
}

function object_names(self, value) {
  return visit_own(value, 3)
}

function assign_all(target, source) {
  // The spread in an object literal: own properties, defined in the target.
  if (!is_object(source) && !$is_text(source)) return undefined
  if ($proxies()) if ($is(source, PROXY)) return copy_proxy(target, source, undefined, 0)
  const keys = visit_own(source, 4)
  for (let i = 0; i < keys[1]; i++) define(target, keys[0][i], get(source, keys[0][i]))
  const symbols = shown_symbols(source)
  for (let i = 0; i < symbols[1]; i++) define(target, symbols[0][i], get(source, symbols[0][i]))
  return undefined
}

function shown_symbols(source) {
  // The symbols of the enumerable own properties.
  return visit_symbols(new_list(), source, 0)
}

function visit_symbols(found, value, all) {
  // Add the symbols of the own properties, or only of those that are enumerable.
  if ($proxies()) if ($is(value, PROXY)) {
    const keys = proxy_keys(value)
    for (let i = 0; i < keys[1]; i++) if (is_symbol(keys[0][i])) if (all || shows(value, keys[0][i])) append(found, keys[0][i])
    return found
  }
  const holder = $is(value, OBJECT) ? value : $is(value, ARRAY) ? value[2] : is_function_object(value) ? value[3]
    : undefined
  if (holder === undefined) return found
  const slots = holder[1]
  for (let i = 0; i < holder[2]; i++)
    if (is_symbol(slots[i * 2])) if (all || enumerable(holder, slots[i * 2 + 1])) append(found, slots[i * 2])
  return found
}

function object_rest(source, taken) {
  const found = new_object(OBJECT_PROTOTYPE)
  if ($proxies()) if ($is(source, PROXY)) {
    copy_proxy(found, source, taken, 0)
    return found
  }
  assign_all(found, source)
  for (let i = 0; i < taken.length; i++) delete_own(found, taken[i])
  return found
}

function object_assign(self, values) {
  const target = argument(values, 0)
  need_object(target)
  for (let i = 1; i < values.length; i++) {
    const source = values[i]
    if ($proxies() && $is(source, PROXY)) copy_proxy(target, source, undefined, 1)
    else if (source !== undefined && source !== null) {
      const keys = visit_own(source, 4)
      for (let k = 0; k < keys[1]; k++) set(target, keys[0][k], get(source, keys[0][k]))
      const symbols = shown_symbols(source)
      for (let k = 0; k < symbols[1]; k++) set(target, symbols[0][k], get(source, symbols[0][k]))
    }
  }
  return target
}

function object_from_entries(self, source) {
  const found = new_object(OBJECT_PROTOTYPE)
  const items = iterate(source, undefined)
  let i = 0
  while (has_more(items, i)) {
    const item = next_item(items, i)
    if (!is_object(item)) type_error(join4("Iterator value ", to_text(item), " is not an entry object", ""))
    define(found, to_key(get(item, 0)), get(item, 1))
    i = i + 1
  }
  return found
}

function limit_object(value, flags) {
  // Take away the permission to add (2) or also to change (4) the properties.
  if ($is(value, OBJECT)) {
    value[4] = value[4] | flags
    if (flags & 4) for (let i = 0; i < value[2]; i++) {
      const entry = value[1][i * 2 + 1]
      if ($is(entry, PROPERTY)) entry[2] = entry[2] | 4
    }
    return value
  }
  if ($is(value, ARRAY)) {
    value[3] = value[3] | flags
    return value
  }
  if (is_object(value)) unsupported("builtin: Object.freeze of a function, a Map or a Set")
  return value
}

function object_freeze(self, value) {
  if ($proxies()) if ($is(value, PROXY)) return proxy_limit(value, 12)
  return limit_object(value, 6)
}

function object_prevent_extensions(self, value) {
  if ($proxies()) if ($is(value, PROXY)) return proxy_limit(value, 2)
  return limit_object(value, 2)
}

function object_is_frozen(self, value) {
  return is_limited(value, 12)
}

function object_is_sealed(self, value) {
  return is_limited(value, 8)
}

function is_limited(value, flags) {
  // Whether an object takes no new properties and all that it has are fixed (8) and also read-only (12).
  if ($proxies()) if ($is(value, PROXY)) return proxy_limited(value, flags)
  if ($is(value, ARRAY)) return value[3] & 4 || value[3] & 2 && value[1] === 0 ? true : false
  if (!$is(value, OBJECT)) return is_object(value) ? false : true
  if (value[4] & 4) return true
  if (!(value[4] & 2)) return false
  for (let i = 0; i < value[2]; i++) if (is_name(value[1][i * 2]) || is_symbol(value[1][i * 2])) {
    const found = entry_flags(value, value[1][i * 2 + 1])
    if ((found & (found & 2 && !(found & 16) ? 8 : flags)) !== (found & 2 && !(found & 16) ? 8 : flags)) return false
  }
  return true
}

function object_seal(self, value) {
  if ($proxies()) if ($is(value, PROXY)) return proxy_limit(value, 8)
  if ($is(value, ARRAY)) if (value[1] > 0 || value[2] !== undefined) unsupported("builtin: Object.seal of an array")
  limit_object(value, 2)
  if ($is(value, OBJECT)) for (let i = 0; i < value[2]; i++) {
    const entry = value[1][i * 2 + 1]
    if ($is(entry, PROPERTY)) entry[2] = entry[2] | 8
    else value[1][i * 2 + 1] = $make(PROPERTY, entry, undefined, value[4] & 1 | 8)
  }
  return value
}

function object_is_extensible(self, value) {
  if ($proxies()) if ($is(value, PROXY)) return proxy_extensible(value)
  if ($is(value, OBJECT)) return value[4] & 2 ? false : true
  if ($is(value, ARRAY)) return value[3] & 2 ? false : true
  return is_object(value) ? true : false
}

function object_create(self, prototype, properties) {
  if (is_object(prototype)) if ($identical(prototype, $prototype("Object")))
    return object_create(undefined, OBJECT_PROTOTYPE, properties)
  if ($is(prototype, OBJECT) ? prototype[4] & 64 : is_object(prototype))
    unsupported("builtin: Object.create with this kind of prototype")
  if (prototype !== null && prototype !== OBJECT_PROTOTYPE && !$is(prototype, OBJECT)) {
    type_error(concat("Object prototype may only be an Object or null: ", to_text(prototype)))
  }
  const found = new_object(prototype)
  if (properties !== undefined) object_define_properties(undefined, found, properties)
  return found
}

function object_get_prototype_of(self, value) {
  need_object(value)
  const tag = $tag_of(value)
  if ($proxies()) if (tag === PROXY) return proxy_prototype(value)
  if (tag === OBJECT) return value[0] === OBJECT_PROTOTYPE ? $prototype("Object") : value[0]
  if (tag === CLASS) return value[5] === undefined ? $prototype("Function") : value[5]
  if (tag === ARRAY) return $prototype("Array")
  if (tag === FUNCTION) {
    if (value[3] !== undefined) if (value[3][0] !== null) return value[3][0]
    if (text_equal(function_kind(name_index(value[2])), "Function")) return $prototype("Function")
  }
  if (tag === MAP) return value[1] === undefined ? $prototype("Set") : $prototype("Map")
  if (tag === PROMISE) return $prototype("Promise")
  if ($is_text(value)) return $prototype("String")
  if (value === true || value === false) return $prototype("Boolean")
  if (is_symbol(value)) return $prototype("Symbol")
  if ($bigints()) if ($is(value, BIGINT)) return $prototype("BigInt")
  if (!is_object(value)) return $prototype("Number")
  unsupported("builtin: this prototype object of the standard library")
}

function object_of(self, value) {
  if (is_nothing(value)) return new_object(OBJECT_PROTOTYPE)
  if (!is_object(value)) unsupported("builtin: an object for a primitive value")
  return value
}

function array_called(self, values) {
  return new_array_object(values)
}

function function_of(self, values) {
  // As an engine that is told to make no code from texts. What the compiler can read, it has compiled.
  eval_error("Code generation from strings disallowed for this context")
}

function new_function(values) {
  return function_of(undefined, values)
}

function promise_called(self, value) {
  type_error("Promise constructor cannot be invoked without 'new'")
}

function map_called(self) {
  type_error("Constructor Map requires 'new'")
}

function set_called(self) {
  type_error("Constructor Set requires 'new'")
}

function reflect_target(value, name) {
  if (!is_object(value)) type_error(join4("Reflect.", name, " called on non-object", ""))
  return undefined
}

function reflect_own_keys(self, value) {
  reflect_target(value, "ownKeys")
  const found = visit_own(value, 3)
  const symbols = object_symbols(undefined, value)
  for (let i = 0; i < symbols[1]; i++) append(found, symbols[0][i])
  return found
}

function reflect_prototype(self, value) {
  reflect_target(value, "getPrototypeOf")
  return object_get_prototype_of(undefined, value)
}

function reflect_has(self, value, key) {
  reflect_target(value, "has")
  return has_property(value, to_key(key)) ? true : false
}

function reflect_get(self, values) {
  const value = argument(values, 0)
  reflect_target(value, "get")
  if (values.length < 3) return get_index(value, argument(values, 1))
  if ($proxies()) if ($is(value, PROXY)) return proxy_get(value, to_key(values[1]), values[2])
  if ($is(value, ARRAY)) if ($is_integer(to_key(values[1])) || $identical(value, values[2])) return get_index(value, values[1])
  if (!$is(value, OBJECT)) unsupported("builtin: Reflect.get with a receiver from this kind of object")
  return object_get(value, to_key(values[1]), values[2])
}

function reflect_apply(self, f, receiver, values) {
  if (!$is(f, FUNCTION)) type_error("Function.prototype.apply was called on a value that is not a function")
  if (!is_object(values)) type_error("CreateListFromArrayLike called on non-object")
  return function_apply(f, receiver, values)
}

function reflect_construct(self, values) {
  const f = argument(values, 0)
  const given = argument(values, 1)
  if (!$is(f, CLASS) && ($is(f, FUNCTION) ? !constructs(f) : 1)) type_error(concat(brief(f), " is not a constructor"))
  if (!is_object(given)) type_error("CreateListFromArrayLike called on non-object")
  const all = exact_elements(array_like(given))
  if (values.length < 3 || $identical(argument(values, 2), f)) return construct_packed(f, all)
  const target = values[2]
  if (is_library(f) || !$is(target, CLASS) && !$is(target, FUNCTION))
    unsupported("builtin: Reflect.construct with this target")
  const made = new_object(instance_prototype(target))
  return constructed(call_packed(f, made, all), made)
}

function reflect_delete(self, value, key) {
  reflect_target(value, "deleteProperty")
  return try_delete(value, to_key(key)) ? true : false
}

function object_is(self, a, b) {
  return same_value(a, b) ? true : false
}

function object_has_own(self, value, key) {
  need_object(value)
  return own_property(value, to_key(key)) !== MISSING ? true : false
}

function object_define_property(self, target, name, descriptor) {
  if (!is_object(target)) type_error("Object.defineProperty called on non-object")
  define_described(target, to_key(name), descriptor)
  return target
}

function object_define_properties(self, target, descriptors) {
  if (!is_object(target)) type_error("Object.defineProperties called on non-object")
  need_object(descriptors)
  const names = own_keys(descriptors)
  for (let i = 0; i < names[1]; i++) {
    const key = names[0][i]
    if (shows(descriptors, key)) define_described(target, key, get(descriptors, key))
  }
  return target
}

function object_symbols(self, value) {
  need_object(value)
  if ($is(value, OBJECT)) if (value[4] & 32) unsupported("builtin: the names in an object of the standard library")
  return visit_symbols(new_list(), value, 1)
}

function global_symbol(self, description) {
  return $make(NAMED, description === undefined ? undefined : to_text(description))
}

function symbol_for(self, name) {
  // The registry is a list of texts, each with its symbol after it.
  const text = to_text(name)
  const found = registered_symbol(text)
  if (found !== MISSING) return found
  const made = $make(NAMED, text)
  append(symbol_registry, text)
  append(symbol_registry, made)
  return made
}

function registered_symbol(text) {
  for (let i = 0; i < symbol_registry[1]; i = i + 2)
    if (text_equal(symbol_registry[0][i], text)) return symbol_registry[0][i + 1]
  return MISSING
}

function symbol_key_for(self, symbol) {
  if (!is_symbol(symbol)) type_error(concat(global_string(undefined, [symbol]), " is not a symbol"))
  const text = symbol_description(symbol)
  if (text === undefined) return undefined
  const found = registered_symbol(text)
  return found !== MISSING && $identical(found, symbol) ? text : undefined
}

function symbol_to_text(self) {
  return symbol_name(symbol_value_of(self))
}

function symbol_value_of(self) {
  if (!is_symbol(self)) type_error("Symbol.prototype.valueOf requires that 'this' be a Symbol")
  return self
}

function mark(object, flag) {
  // 8 for the arguments of a function, 16 for a regular expression, 128 for a date.
  object[4] = object[4] | flag
  return undefined
}

function own_keys(value) {
  // All names and symbols of the own properties, as keys.
  const names = visit_own(value, 3)
  for (let i = 0; i < names[1]; i++) names[0][i] = key_of_text(names[0][i])
  return visit_symbols(names, value, 1)
}

function holder_of(target, key) {
  // The object that has or would have an own property.
  if ($is(target, OBJECT)) return target
  if ($is(target, ARRAY) && !$is_integer(key) && key !== $key("length")) {
    if (target[2] === undefined) target[2] = new_object(null)
    return target[2]
  }
  if (!is_function_object(target) || $is(target, CLASS) && key === $key("prototype"))
    unsupported("builtin: Object.defineProperty of this kind of object")
  if (key === $key("prototype")) function_prototype(target)
  return properties_of(target)
}

function entry_flags(holder, entry) {
  const shared = holder[4] & 4 ? 12 : 0
  return shared | ($is(entry, PROPERTY) ? entry[2] : holder[4] & 1)
}

function describes(descriptor, key) {
  return has_property(descriptor, key)
}

function described_flag(descriptor, key, flag, old) {
  return describes(descriptor, key) ? truthy(get(descriptor, key)) ? 0 : flag : old & flag
}

function described_function(descriptor, key, old, what) {
  if (!describes(descriptor, key)) return old
  const value = get(descriptor, key)
  if (value !== undefined && !$is(value, FUNCTION)) type_error(concat(what, to_text(value)))
  return value
}

function define_described(target, key, descriptor) {
  const wrong = define_own(target, key, descriptor)
  if (wrong === 0) return undefined
  if (wrong === 1) type_error(concat("Cannot redefine property: ", key_name(key)))
  if (wrong === 2) type_error(join4("Cannot define property ", key_name(key), ", object is not extensible", ""))
  trap_returned($key("defineProperty"), key, "falsish", "")
}

function define_own(target, key, descriptor) {
  // ValidateAndApplyPropertyDescriptor: 0, or why not: 1 the old property is fixed, 2 there can be no new one,
  // 3 the trap of a Proxy does not want it.
  if (!is_object(descriptor)) type_error(concat("Property description must be an object: ", to_text(descriptor)))
  if ($proxies()) if ($is(target, PROXY)) return proxy_define(target, key, descriptor)
  if ($is(target, ARRAY)) if ($is_integer(key) || key === $key("length")) return define_element(target, key, descriptor)
  const holder = holder_of(target, key)
  const entry = own_entry(holder, key)
  let old = entry === MISSING ? 13 : entry_flags(holder, entry)
  // The name and the length that a function has from its declaration can be replaced.
  if (entry === MISSING && is_function_object(target) && (key === $key("name") || key === $key("length"))) old = 5
  const accessor = describes(descriptor, $key("get")) || describes(descriptor, $key("set"))
  const plain = describes(descriptor, $key("value")) || describes(descriptor, $key("writable"))
  if (accessor && plain)
    type_error(concat("Invalid property descriptor. Cannot both specify accessors and a value or writable attribute, ",
      outline(descriptor)))
  const kind = accessor ? 2 : plain ? 0 : old & 2
  if (entry !== MISSING && old & 16) {
    if (accessor || describes(descriptor, $key("value")) && !same_value(get(descriptor, $key("value")), property_get(entry, target)))
      return 1
    return 0
  }
  const same = entry !== MISSING && kind === (old & 2)
  let flags = kind | described_flag(descriptor, $key("enumerable"), 1, old)
  flags = flags | described_flag(descriptor, $key("configurable"), 8, old)
  if (kind === 0) flags = flags | described_flag(descriptor, $key("writable"), 4, same ? old : 4)
  const before = !same ? undefined : $is(entry, PROPERTY) ? entry[0] : entry
  const second = same && kind === 2 ? entry[1] : undefined
  const value = kind === 2 ? described_function(descriptor, $key("get"), before, "Getter must be a function: ")
    : describes(descriptor, $key("value")) ? get(descriptor, $key("value")) : before
  const setter = kind === 2 ? described_function(descriptor, $key("set"), second, "Setter must be a function: ")
    : undefined
  if (entry !== MISSING && old & 8) {
    const fixed = kind === 2 || (old & 4) !== 0
    if (!same || (flags & 9) !== (old & 9) || (old & 4) !== 0 && (flags & 4) === 0 ||
        fixed && (!same_value(value, before) || !same_value(setter, second))) return 1
  }
  if (entry === MISSING && holder[4] & 2) return 2
  if ($is(target, CLASS)) if (key === $key("name")) rename_class(target, kind === 2 ? undefined : value)
  const made = flags === (holder[4] & 1) ? value : $make(PROPERTY, value, setter, flags)
  if (entry === MISSING) insert(holder, key, made)
  else holder[1][find(holder[1], holder[2] * 2, key)] = made
  return 0
}

function define_element(array, key, descriptor) {
  // `define_own` of an element of an array or its length, which can only become what an assignment makes of it.
  const length = key === $key("length")
  const old = own_property(array, key) !== MISSING
  const other = length || !old || array[3] & 4 ? 1 : 0
  const accessor = describes(descriptor, $key("get")) || describes(descriptor, $key("set"))
  const hidden = described_flag(descriptor, $key("enumerable"), 1, length || !old ? 1 : 0)
  const fixed = described_flag(descriptor, $key("configurable"), 1, other)
  const still = described_flag(descriptor, $key("writable"), 1, !old || array[3] & 4 ? 1 : 0)
  const given = describes(descriptor, $key("value"))
  const value = get(descriptor, $key("value"))
  if (!old && array[3] & 2) return 2
  if (array[3] & 4) return accessor || !fixed || !still || (length ? !hidden : hidden) ||
    given && !same_value(get(array, key), value) ? 1 : 0
  if (length && (accessor || !hidden || !fixed)) return 1
  if (accessor || still || !length && (hidden || fixed)) unsupported("builtin: Object.defineProperty of this kind of object")
  if (given || !old) set(array, key, value)
  return 0
}

function object_own_descriptor(self, value, name) {
  need_object(value)
  return own_descriptor(value, to_key(name))
}

function object_own_descriptors(self, value) {
  const found = new_object(OBJECT_PROTOTYPE)
  const names = own_keys(value)
  for (let i = 0; i < names[1]; i++) define(found, names[0][i], own_descriptor(value, names[0][i]))
  return found
}

function own_descriptor(value, key) {
  if ($proxies()) if ($is(value, PROXY)) return proxy_descriptor(value, key)
  let entry = own_property(value, key)
  if (entry === MISSING) return undefined
  let flags = 0
  const others = $is(value, OBJECT) ? value : $is(value, ARRAY) ? value[2]
    : is_function_object(value) ? value[3] : undefined
  const own = others === undefined ? MISSING : own_entry(others, key)
  if (own !== MISSING) {
    entry = own
    flags = entry_flags(others, entry)
  } else if ($is(value, ARRAY)) {
    flags = (value[3] & 4 ? 12 : 0) | (key === $key("length") ? 9 : 0)
  } else if ($is_text(value)) {
    flags = key === $key("length") ? 13 : 12
    entry = get(value, key)
  } else {
    flags = key === $key("prototype") ? 13 : 5
    entry = get(value, key)
  }
  const found = new_object(OBJECT_PROTOTYPE)
  if (flags & 16) {
    define(found, $key("value"), property_get(entry, value))
    define(found, $key("writable"), true)
  } else if (flags & 2) {
    define(found, $key("get"), entry[0])
    define(found, $key("set"), entry[1])
  } else {
    define(found, $key("value"), $is(entry, PROPERTY) ? entry[0] : entry)
    define(found, $key("writable"), flags & 4 ? false : true)
  }
  define(found, $key("enumerable"), flags & 1 ? false : true)
  define(found, $key("configurable"), flags & 8 ? false : true)
  return found
}

function object_set_prototype_of(self, target, prototype) {
  if (target === undefined || target === null) type_error("Object.setPrototypeOf called on null or undefined")
  if (prototype !== null && !is_object(prototype))
    type_error(concat("Object prototype may only be an Object or null: ", to_text(prototype)))
  if (!is_object(target)) return target
  if ($proxies()) if ($is(target, PROXY)) {
    if (!proxy_set_prototype(target, prototype)) type_error("'setPrototypeOf' on proxy: trap returned falsish for property 'undefined'")
    return target
  }
  if (is_object(prototype)) {
    if ($is(target, OBJECT)) if ($identical(prototype, $prototype("Object")))
      return set_prototype(target, OBJECT_PROTOTYPE)
    if ($is(target, FUNCTION)) if ($identical(prototype, $prototype("Function"))) return set_prototype(target, null)
    if ($is(prototype, OBJECT)) if (prototype[4] & 64)
      unsupported("builtin: Object.setPrototypeOf to a prototype of the standard library")
  }
  return set_prototype(target, prototype)
}

function set_prototype(target, prototype) {
  if ($is(target, CLASS)) {
    if (!is_function_object(prototype)) unsupported("builtin: Object.setPrototypeOf of a class to this value")
    target[5] = prototype
    return target
  }
  const own = $is(target, OBJECT)
  if (!own && !$is(target, FUNCTION)) unsupported("builtin: Object.setPrototypeOf of this kind of object")
  if (is_object(prototype) && !$is(prototype, OBJECT) && (own || !is_function_object(prototype)))
    unsupported("builtin: Object.setPrototypeOf to this kind of object")
  if (own && target[4] & 2 && !$identical(target[0], prototype))
    type_error(concat(outline(target), " is not extensible"))
  let holder = prototype
  while (is_object(holder)) {
    if ($identical(holder, target)) type_error("Cyclic __proto__ value")
    holder = $is(holder, OBJECT) ? holder[0] : $is(holder, CLASS) ? holder[5]
      : holder[3] === undefined ? undefined : holder[3][0]
  }
  if (own) target[0] = prototype
  else properties_of(target)[0] = prototype
  return target
}

function object_has_own_property(self, key) {
  const name = to_key(key)
  need_object(self)
  return own_property(self, name) !== MISSING ? true : false
}

function object_property_is_enumerable(self, key) {
  return shows(self, to_key(key)) ? true : false
}

function shows(value, key) {
  // Whether a value has an own property with this key that is enumerable.
  if ($proxies()) if ($is(value, PROXY)) {
    const own = proxy_descriptor(value, key)
    return own === undefined ? 0 : get(own, $key("enumerable")) === true
  }
  const entry = own_property(value, key)
  if (entry === MISSING) return 0
  const others = $is(value, OBJECT) ? value : $is(value, ARRAY) ? value[2]
    : is_function_object(value) ? value[3] : undefined
  const own = others === undefined ? MISSING : own_entry(others, key)
  return own === MISSING ? $is_integer(key) : enumerable(others, own)
}

function object_is_prototype_of(self, value) {
  if (!$is(value, OBJECT)) return false
  let holder = value[0]
  while ($is(holder, OBJECT)) {
    if ($identical(holder, self)) return true
    holder = holder[0]
  }
  return false
}

function object_to_text(self) {
  const tag = $tag_of(self)
  if ($mentions(4)) if (self !== undefined && self !== null) {
    const text = get(self, $symbol(4))
    if ($is_text(text)) return join4("[object ", text, "]", "")
  }
  if (self === undefined) return "[object Undefined]"
  if (self === null) return "[object Null]"
  if (tag === ARRAY) return "[object Array]"
  if ($proxies()) if (tag === PROXY) return proxy_is_array(self) ? "[object Array]" : "[object Object]"
  if (tag === OBJECT) if (self[4] & 32) {
    const text = own_entry(self, $symbol(4))
    if (text !== MISSING) return join4("[object ", text, "]", "")
    if (self[0] !== null) unsupported("builtin: the text of a prototype of the standard library")
  }
  if (tag === OBJECT && self[4] & 8) return "[object Arguments]"
  if (tag === OBJECT && self[4] & 16) return "[object RegExp]"
  if (tag === OBJECT && self[4] & 128) return "[object Date]"
  if (tag === CLASS) return "[object Function]"
  if (tag === FUNCTION) return join4("[object ", $is_integer(self[2]) ? function_kind(name_index(self[2])) : "Function", "]", "")
  if (is_symbol(self)) return "[object Symbol]"
  if ($bigints()) if ($is(self, BIGINT)) return "[object BigInt]"
  if (tag === TEXT) return "[object String]"
  if (self === true || self === false) return "[object Boolean]"
  if (tag === 0 || tag === FLOAT) return "[object Number]"
  if (tag === MAP) return self[1] === undefined ? "[object Set]" : "[object Map]"
  if (tag === PROMISE) return "[object Promise]"
  if (tag === ITERATOR) {
    if (self[0] === 8) return "[object Generator]"
    unsupported("builtin: the text of an iterator")
  }
  return is_error(self) ? "[object Error]" : "[object Object]"
}

function object_value_of(self) {
  need_object(self)
  return self
}

function function_to_text(self) {
  if (!is_function_object(self)) type_error("Function.prototype.toString requires that 'this' be a Function")
  const place = self[2] / 1099511627776 * 12 - 12
  if (place < 0) {
    const bound = self[1] === PACKED && self[3] !== undefined && own_entry(self[3], NAME) !== MISSING
    const name = bound ? "" : function_name(name_index(self[2]))
    return join4("function ", name, "() { [native code] }", "")
  }
  if (four_bytes(function_places, place + 8) === 0) unsupported("function-text: a function with a computed list of parameters")
  const source = four_bytes(function_places, place)
  const start = four_bytes(function_places, place + 4)
  const end = four_bytes(function_places, place + 8)
  const text = source_text(source / 2)
  if (source % 2) return slice_text(text, start, end)
  const found = $new_text((end - start) * 2)
  for (let i = start; i < end; i++) {
    $set_text_byte(found, (i - start) * 2, 0)
    $set_text_byte(found, (i - start) * 2 + 1, $text_byte(text, i))
  }
  return found
}

function four_bytes(text, at) {
  return (($text_byte(text, at) * 256 + $text_byte(text, at + 1)) * 256 + $text_byte(text, at + 2)) * 256 +
    $text_byte(text, at + 3)
}

function function_call(self, values) {
  if (!$is(self, FUNCTION)) {
    not_callable(self, "the value")
    return construct_packed(self, drop_first(values, 1))
  }
  return call_packed(self, argument(values, 0), drop_first(values, 1))
}

function drop_first(values, count) {
  if (values.length <= count) return $new_array(0, undefined)
  const found = $new_array(values.length - count, undefined)
  for (let i = count; i < values.length; i++) found[i - count] = values[i]
  return found
}

function function_apply(self, receiver, values) {
  if (!$is(self, FUNCTION)) {
    not_callable(self, "the value")
    return construct_packed(self, is_nothing(values) ? $new_array(0, undefined) : exact_elements(array_like(values)))
  }
  if (values === undefined || values === null) return call0(self, receiver)
  if (!$is(values, ARRAY)) {
    if (!is_object(values)) type_error("CreateListFromArrayLike called on non-object")
    return call_packed(self, receiver, exact_elements(array_from(undefined, values, undefined, undefined)))
  }
  return call_packed(self, receiver, exact_elements(values))
}

function function_bind(self, values) {
  if (!$is(self, FUNCTION)) not_callable(self, "the value")
  const receiver = argument(values, 0)
  const first = drop_first(values, 1)
  const code = $code((ignored, more) => {
    const all = $new_array(first.length + more.length, undefined)
    for (let i = 0; i < first.length; i++) all[i] = first[i]
    for (let i = 0; i < more.length; i++) all[i + first.length] = more[i]
    return call_packed(self, receiver, all)
  })
  const length = self[2] % 256 - first.length
  const others = new_object(null)
  define_hidden(others, $key("name"), concat("bound ", function_name(name_index(self[2]))))
  define_hidden(others, NAME, self)
  return $make(FUNCTION, code, PACKED, length < 0 ? 0 : length, others)
}

function console_log(self, values) {
  $write(utf8(concat(log_text(values), "\n")))
  return undefined
}

function console_error(self, values) {
  $write_error(utf8(concat(log_text(values), "\n")))
  return undefined
}
'''

# These come from the platform's mathematical library.
SOURCE += "".join(f"""
function math_{name}(self, value) {{
  return number($float_{operation}(as_float(to_number(value))))
}}
""" for name, operation in [("fround", "single"), *((name, name) for name in (
    "exp", "expm1", "log", "log1p", "log2", "log10", "cbrt", "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh",
    "tanh", "asinh", "acosh", "atanh"))])
