"""Routines of the runtime: objects, properties, functions and classes.

The fields of the objects:

    OBJECT    prototype, slots, number of properties, how many of them have integer names, flags
    ARRAY     elements, length, OBJECT of other properties or undefined, flags
    FUNCTION  code, number of its arguments or PACKED, name and length, OBJECT of properties or undefined
    CLASS     the same four, prototype of its instances, parent or undefined
    PROPERTY  value or getter, setter, flags

`slots` holds a key and a value for each property, integer names first in
ascending order and the others in order of insertion. That is the order in
which JavaScript enumerates them. A key is an integer, the constant of a name
that occurs in the program, or a text. The value is a PROPERTY if it is an
accessor or differs from its object in being enumerable or writable.

Flags of an OBJECT or ARRAY: 1, its plain properties are not enumerable; 2, it takes no new ones; 4, it is
frozen; 8, an arguments object; 65536, the namespace of a module. Flags of a PROPERTY: 1, not enumerable; 2, an
accessor; 4, read-only; 8, not configurable; 16, of a namespace: it looks writable, but only the module changes it.

The object with the properties of a function holds the prototype that the program gave the function, if it did.
"""

SOURCE = r'''
function new_object(prototype) {
  return $make(OBJECT, prototype, $new_array(4, undefined), 0, 0, 0)
}

function new_prototype(parent, info) {
  // Its first entry has a name that no program can mention, and tells the name of the class. The property
  // `constructor`, with which a class refers to itself, exists only in a program that mentions it.
  const above = $is(parent, CLASS) ? parent[4] : $is(parent, FUNCTION) ? function_prototype(parent) : parent
  if (constructor_key === MISSING) return $make(OBJECT, above, [NAME, info, undefined, undefined], 1, 0, 1)
  return $make(OBJECT, above, [NAME, info, constructor_key, $make(PROPERTY, undefined, undefined, 1)], 2, 0, 1)
}

function link_constructor(c) {
  if (constructor_key === MISSING) return undefined
  const property = own_entry(c[4], constructor_key)
  property[0] = c
  return undefined
}

function new_statics() {
  return $make(OBJECT, null, $new_array(4, undefined), 0, 0, 1)
}

function rename_class(c, name) {
  const slots = c[4][1]
  slots[find(slots, c[4][2] * 2, NAME)] = $is_text(name) ? name : UNREADY
  return undefined
}

function name_index(info) {
  // The number of a name in what describes a function, without the number of its text above it.
  return info / 256 % 4294967296
}

function name_of_class(info) {
  if ($is_integer(info)) return function_name(name_index(info))
  if ($is(info, PROPERTY)) return name_of_class(info[0])
  if (!$is_text(info)) unsupported("class-name: showing a class whose name is no string")
  return info
}

function find(slots, end, key) {
  // The place of the value of a key, or -1.
  if ($is_text(key)) return find_text(slots, end, key)
  const at = $find_word(slots, end, 2, key)
  return at < 0 ? -1 : at + 1
}

function find_text(slots, end, key) {
  for (let i = 0; i < end; i = i + 2) {
    const other = slots[i]
    if ($is_text(other)) if (text_equal(other, key)) return i + 1
  }
  return -1
}

function key_of_text(text) {
  const index = index_of_text(text)
  return index >= 0 ? index : known_key(text_hash(text), text)
}

function text_hash(text) {
  let value = 0
  const size = text.length
  for (let i = 0; i < size; i++) value = value * 31 + $text_byte(text, i) & 1073741823
  return value
}

function index_of_text(text) {
  // The value of the spelling of an array index, or -1.
  const count = text.length / 2
  if (count === 0 || count > 10) return -1
  let value = 0
  for (let i = 0; i < count; i++) {
    const digit = unit_at(text, i) - 48
    if (digit < 0 || digit > 9 || digit === 0 && i === 0 && count > 1) return -1
    value = value * 10 + digit
  }
  return value < 4294967295 ? value : -1
}

function to_key(value) {
  if ($is_integer(value) && $below(value, 4294967295)) return value
  if ($is_text(value)) return key_of_text(value)
  if (is_symbol(value)) return value
  const found = to_primitive(value, 1)
  if (is_symbol(found)) return found
  return key_of_text(to_text(found))
}

function key_name(key) {
  if ($is_integer(key)) return integer_text(key)
  if ($is_text(key)) return key
  if (is_symbol(key)) return symbol_name(key)
  return key_text($special_payload(key))
}

function symbol_name(symbol) {
  return join4("Symbol(", symbol_text(symbol), ")", "")
}

function symbol_text(symbol) {
  const found = symbol_description(symbol)
  return found === undefined ? "" : found
}

function symbol_description(symbol) {
  if ($is(symbol, NAMED)) return symbol[0]
  if (symbol === $symbol(0)) return "Symbol.iterator"
  if (symbol === $symbol(1)) return "Symbol.asyncIterator"
  if (symbol === $symbol(2)) return "Symbol.hasInstance"
  if (symbol === $symbol(3)) return "Symbol.toPrimitive"
  if (symbol === $symbol(4)) return "Symbol.toStringTag"
  if (symbol === $symbol(5)) return "Symbol.match"
  if (symbol === $symbol(6)) return "Symbol.matchAll"
  if (symbol === $symbol(7)) return "Symbol.replace"
  if (symbol === $symbol(8)) return "Symbol.search"
  return symbol === $symbol(9) ? "Symbol.split" : "Symbol.species"
}

function is_symbol(value) {
  return $special_kind(value) === SYMBOL || $is(value, NAMED)
}

function is_name(key) {
  // Whether the key of a property is a text, and neither a symbol nor private.
  return $special_kind(key) < SYMBOL && !$is(key, NAMED) && !$is(key, TUPLE)
}

function get(value, key) {
  const tag = $tag_of(value)
  if (tag === OBJECT) return object_get(value, key, value)
  if (tag === ARRAY) return array_get(value, key)
  if (tag === TEXT) return text_get(value, key)
  if (tag === FUNCTION || tag === CLASS) return function_get(value, key, value)
  if (tag === MAP) return map_get_property(value, key)
  if (tag === ITERATOR) return value[0] === 8 ? generator_member(key) : iterator_member(key)
  if (tag === PROMISE) return promise_member(key)
  if ($proxies()) if (tag === PROXY) return proxy_get(value, key, value)
  if (value === undefined || value === null)
    type_error(join4("Cannot read properties of ", to_text(value), " (reading '", concat(key_name(key), "')")))
  if (is_symbol(value)) return key === $key("description") ? symbol_description(value) : symbol_member(key)
  if ($bigints()) if ($is(value, BIGINT)) return bigint_member(key)
  return value === true || value === false ? boolean_member(key) : number_member(key)
}

function join4(a, b, c, d) {
  return concat(concat(concat(a, b), c), d)
}

function object_get(object, key, self) {
  if (object[4] & 4096) if ($is_integer(key)) return view_get(object[1][1], key)
  let holder = object
  while (1) {
    const slots = holder[1]
    const at = find(slots, holder[2] * 2, key)
    if (at >= 0) {
      const found = slots[at]
      return $is(found, PROPERTY) ? property_get(found, self) : found
    }
    if (holder[4] & 32) absent_static(holder, key)
    const above = holder[0]
    if (!$is(above, OBJECT)) {
      if (above !== null && key === $key("__proto__")) return object_get_prototype_of(undefined, self)
      return above === null ? undefined : object_member(key)
    }
    holder = above
  }
}

function property_get(property, self) {
  if (!(property[2] & 2)) return property[0]
  const getter = property[0]
  return getter === undefined ? undefined : call0(getter, self)
}

function get_length(value) {
  if ($is(value, ARRAY)) return value[1]
  if ($is_text(value)) return value.length / 2
  if ($is(value, OBJECT)) if (value[4] & 4096) return value[1][1][2]
  return get(value, $key("length"))
}

function get_index(value, key) {
  if ($is_integer(key)) {
    if ($is(value, ARRAY)) if ($below(key, value[1])) return present(value[0][key])
    if ($is(value, OBJECT)) if (value[4] & 4096) return view_get(value[1][1], key)
    if ($is_text(value)) if ($below(key, value.length / 2)) return slice_text(value, key, key + 1)
  }
  if (value === undefined || value === null)
    type_error(join4("Cannot read properties of ", to_text(value), " (reading '", concat(to_text(key), "')")))
  return get(value, to_key(key))
}

function present(element) {
  return element === HOLE ? undefined : element
}

function array_get(array, key) {
  if ($is_integer(key)) return $below(key, array[1]) ? present(array[0][key]) : undefined
  if (key === $key("length")) return array[1]
  const others = array[2]
  if (others !== undefined) {
    const at = find(others[1], others[2] * 2, key)
    if (at >= 0) return property_get_plain(others[1][at], array)
  }
  return array_member(key)
}

function property_get_plain(found, self) {
  return $is(found, PROPERTY) ? property_get(found, self) : found
}

function text_get(text, key) {
  if ($is_integer(key)) return $below(key, text.length / 2) ? slice_text(text, key, key + 1) : undefined
  if (key === $key("length")) return text.length / 2
  return text_member(key)
}

function function_get(value, key, self) {
  let holder = value
  while (1) {
    const others = holder[3]
    if (others !== undefined) {
      const at = find(others[1], others[2] * 2, key)
      if (at >= 0) return property_get_plain(others[1][at], self)
    }
    if (key === $key("name")) return function_name(name_index(holder[2]))
    if (key === $key("length")) return holder[2] % 256
    if (others !== undefined) if (others[4] & 32) absent_static(others, key)
    if (!$is(holder, CLASS)) {
      if (key === $key("prototype")) if (function_constructs(name_index(holder[2]))) return function_prototype(holder)
      const above = others === undefined ? null : others[0]
      if (above === null) {
        if (key === $key("prototype")) return undefined
        if (key === constructor_key) if (!text_equal(function_kind(name_index(holder[2])), "Function"))
          unsupported("builtin: the constructor of async functions and generators")
        return function_member(key)
      }
      if ($is(above, OBJECT)) return object_get(above, key, self)
      holder = above
      continue
    }
    if (key === $key("prototype")) return holder[4]
    if (holder[5] === undefined) return function_member(key)
    holder = holder[5]
  }
}

function absent_member(key, missing, holder) {
  // A name that is no member and that the program does not spell out. It is undefined only if JavaScript has no
  // such member either.
  if (!$is_text(key)) return undefined
  return absent_text(key, missing, holder)
}

function absent_text(name, missing, holder) {
  const size = name.length
  const last = missing.length - size - 2
  for (let i = 0; i < last; i = i + 2) {
    if ($text_byte(missing, i + 1) === 32) if (text_equal_at(missing, i + 2, name, size))
      if ($text_byte(missing, i + size + 3) === 32) absent(name, holder)
  }
  return undefined
}

function text_equal_at(text, start, name, size) {
  return $compare_text(text, start, name, 0, size) === 0 ? 1 : 0
}

function absent_static(holder, key) {
  // A member of an object of the standard library that is not there. The text starts with the name of the object.
  const others = own_entry(holder, OTHERS)
  if (others === MISSING) return undefined
  const name = key_name(key)
  const end = text_find(others, " ", 0)
  const last = others.length - name.length - 2
  for (let i = end * 2; i < last; i = i + 2)
    if ($text_byte(others, i + 1) === 32) if (text_equal_at(others, i + 2, name, name.length))
      if ($text_byte(others, i + name.length + 3) === 32)
        unsupported(join4("builtin: '", slice_text(others, 0, end), name, "'"))
  return undefined
}

function new_members(prototype) {
  return $make(OBJECT, prototype, $new_array(16, undefined), 0, 0, 1)
}

function finish_members(object, others, flags) {
  insert(object, OTHERS, others)
  object[4] = 33 + flags
  return undefined
}

function absent_value(object, key, path) {
  const stop = $make(FUNCTION, $code((self) => {
    unsupported(join4("builtin: '", path, "'", ""))
  }), 0, 0, undefined)
  return insert(object, key, $make(PROPERTY, stop, undefined, 3))
}

function absent(name, holder) {
  unsupported(join4("builtin-method: ", holder, ".prototype.", name))
}

function unsupported(what) {
  $write_error(utf8(join4("typescript.unsupported.", what, " is not implemented", "\n")))
  $stop("")
}

function get_member(key) {
  // A name of the global object that may be missing.
  return get(global_object, key)
}

function get_global(key) {
  const entry = own_entry(global_object, key)
  if (entry === MISSING) not_defined(key)
  return property_get_plain(entry, global_object)
}

function set_global(key, value) {
  if (own_entry(global_object, key) === MISSING) not_defined(key)
  return set(global_object, key, value)
}

function not_defined(key) {
  const text = concat(key_name(key), " is not defined")
  if ($catches()) $raise(construct1($error("ReferenceError"), text))
  report(concat("ReferenceError: ", text))
}

function absent_global(object, key, name) {
  // A name that Node gives every program must not look undefined.
  const stop = $make(FUNCTION, $code((self) => {
    unsupported(join4("global: the global '", name, "'", ""))
  }), 0, 0, undefined)
  return define(object, key, $make(PROPERTY, stop, undefined, 3))
}

function set(value, key, element) {
  const tag = $tag_of(value)
  if (tag === OBJECT) return object_set(value, key, element, value)
  if (tag === ARRAY) return array_set(value, key, element)
  if (tag === FUNCTION || tag === CLASS) return function_set(value, key, element)
  if ($proxies()) if (tag === PROXY) return proxy_set_strict(value, key, element)
  if (value === undefined || value === null)
    type_error(join4("Cannot set properties of ", to_text(value), " (setting '", concat(key_name(key), "')")))
  if (tag === MAP || tag === ITERATOR || tag === PROMISE)
    unsupported("builtin-property: a new property of a Map, a Set, a Promise or an iterator")
  const text = concat(join4(type_name(value), " '", to_text(value), "'"), "")
  if ($is_text(value)) if (own_property(value, key) !== MISSING)
    type_error(join4("Cannot assign to read only property '", key_name(key), "' of ", text))
  type_error(join4("Cannot create property '", key_name(key), "' on ", text))
}

function object_set(object, key, value, self) {
  if (object[4] & 4096) if ($is_integer(key)) return view_set(object[1][1], key, value)
  const slots = object[1]
  const at = find(slots, object[2] * 2, key)
  if (at >= 0) {
    const old = slots[at]
    if ($is(old, PROPERTY)) return property_set(old, key, value, self)
    if (object[4] & 36) {
      if (object[4] & 32) unsupported(concat("builtin: a change of ", key_name(key)))
      read_only(key, self)
    }
    slots[at] = value
    return undefined
  }
  const inherited = inherited_property(object[0], key)
  if (inherited !== undefined) if (inherited[2] & 22) return property_set(inherited, key, value, self)
  if (object[4] & 2) not_extensible(key)
  if (key === $key("__proto__")) if (inherits_object(object)) return literal_prototype(self, value)
  insert(object, key, object[4] & 1 ? $make(PROPERTY, value, undefined, 0) : value)
  return undefined
}

function inherited_property(prototype, key) {
  let holder = prototype
  while ($is(holder, OBJECT)) {
    const at = find(holder[1], holder[2] * 2, key)
    if (at >= 0) {
      const found = holder[1][at]
      return $is(found, PROPERTY) ? found : undefined
    }
    holder = holder[0]
  }
  return undefined
}

function property_set(property, key, value, self) {
  const flags = property[2]
  if (flags & 16) read_only(key, self)
  if (flags & 2) {
    const setter = property[1]
    if (setter === undefined)
      type_error(join4("Cannot set property ", key_name(key), join4(" of ", outline(self), "", ""),
        " which has only a getter"))
    call1(setter, self, value)
    return undefined
  }
  if (flags & 4) read_only(key, self)
  property[0] = value
  return undefined
}

function read_only(key, object) {
  const end = join4("' of object '", outline(object), "'", "")
  type_error(join4("Cannot assign to read only property '", key_name(key), end, ""))
}

function outline(value) {
  // An object in a message.
  if ($is(value, ARRAY)) return "[object Array]"
  if ($is(value, FUNCTION) || $is(value, CLASS)) return "[object Function]"
  if ($proxies()) if ($is(value, PROXY)) return proxy_class(value)
  if ($is(value, OBJECT)) if (value[4] & 65536) return "[object Module]"
  return join4("#<", class_name(value), ">", "")
}

function is_error(value) {
  // The prototype of all errors has a mark.
  let holder = value
  while ($is(holder, OBJECT)) {
    if (holder[4] & 1024) return 1
    holder = holder[0]
  }
  return 0
}

function error_text(value) {
  const name = get(value, $key("name"))
  const message = get(value, $key("message"))
  const first = name === undefined ? "Error" : to_text(name)
  const last = message === undefined ? "" : to_text(message)
  return first.length === 0 ? last : last.length === 0 ? first : join4(first, ": ", last, "")
}

function add_stack(target) {
  // The property `stack`, whose text is formed when somebody reads it first. There are no lines for the calls.
  const getter = $make(FUNCTION, $code((self) => stack_of(self)), 0, $info("", 0), undefined)
  const setter = $make(FUNCTION, $code((self, value) => set_stack(self, value)), 1, $info("", 1), undefined)
  return define(target, $key("stack"), $make(PROPERTY, getter, setter, 3))
}

function capture_stack(target) {
  if (!is_object(target)) type_error("Invalid argument")
  add_stack(target)
  return undefined
}

function set_stack(object, value) {
  return define(object, $key("stack"), $make(PROPERTY, value, undefined, 1))
}

function stack_of(error) {
  if ($defines("prepareStackTrace")) {
    const kind = $error("Error")
    const prepare = get(kind, $key("prepareStackTrace"))
    if ($is(prepare, FUNCTION)) {
      set_stack(error, undefined)
      const sites = new_list()
      const count = to_integer(get(kind, $key("stackTraceLimit")))
      for (let i = 0; i < count; i++) append(sites, construct0($error("CallSite")))
      const made = call2(prepare, kind, error, sites)
      set_stack(error, made)
      return made
    }
  }
  const text = error_text(error)
  set_stack(error, text)
  return text
}

function get_proto(value) {
  // The property `__proto__`, which is the prototype unless the program made an ordinary one.
  const key = $key("__proto__")
  if (value === undefined || value === null) return get(value, key)
  let holder = value
  while ($is(holder, OBJECT)) {
    if (own_entry(holder, key) !== MISSING) return get(value, key)
    holder = holder[0]
  }
  return holder === null ? undefined : object_get_prototype_of(undefined, value)
}

function literal_prototype(object, prototype) {
  if (prototype !== null && !is_object(prototype)) return undefined
  return object_set_prototype_of(undefined, object, prototype)
}

function inherits_object(value) {
  let holder = value
  while ($is(holder, OBJECT)) holder = holder[0]
  return holder !== null
}

function class_name(value) {
  // The name of the class that made an object.
  if ($is(value, MAP)) return value[1] === undefined ? "Set" : "Map"
  if (!$is(value, OBJECT)) return "Object"
  let holder = value[0]
  while ($is(holder, OBJECT)) {
    const info = own_entry(holder, NAME)
    if (info !== MISSING) return name_of_class(info)
    holder = holder[0]
  }
  return "Object"
}

function set_index(value, key, element) {
  if ($is_integer(key)) if ($is(value, ARRAY)) if ($below(key, value[1])) if (!(value[3] & 4)) {
    value[0][key] = element
    return undefined
  }
  if ($is_integer(key)) if ($is(value, OBJECT)) if (value[4] & 4096) return view_set(value[1][1], key, element)
  if (value === undefined || value === null)
    type_error(join4("Cannot set properties of ", to_text(value), " (setting '", concat(to_text(key), "')")))
  return set(value, to_key(key), element)
}

function array_set(array, key, value) {
  if ($is_integer(key)) {
    if (key < array[1]) {
      if (array[3] & 2) if (array[0][key] === HOLE) not_extensible(key)
      if (array[3] & 4) read_only(key, array)
      array[0][key] = value
      return undefined
    }
    if (array[3] & 2) not_extensible(key)
    if (key > array[1]) set_length(array, key)
    append(array, value)
    return undefined
  }
  if (key === $key("length")) {
    if (array[3] & 4) read_only(key, array)
    const length = to_number(value)
    if (!$is_integer(length) || length < 0 || length > 4294967295) range_error("Invalid array length")
    set_length(array, length)
    return undefined
  }
  if (array[2] === undefined) {
    if (array[3] & 2) not_extensible(key)
    array[2] = new_object(null)
  }
  return object_set(array[2], key, value, array)
}

function not_extensible(key) {
  type_error(join4("Cannot add property ", key_name(key), ", object is not extensible", ""))
}

function set_length(array, length) {
  const old = array[1]
  if (length > old + 16777216) unsupported("sparse-array: a gap of this size in an array")
  if (length > array[0].length) grow(array, length)
  const elements = array[0]
  if (length < old) $fill_fields(elements, length, old - length, HOLE)
  array[1] = length
  return undefined
}

function grow(array, length) {
  const old = array[0]
  const count = array[1]
  const capacity = $buffer_capacity(old.length, length < 4 ? 4 : length)
  if (capacity < 0) range_error("Invalid array length")
  const elements = $new_array(capacity, HOLE)
  $copy_fields(elements, 0, old, 0, count)
  array[0] = elements
  return undefined
}

function append(array, value) {
  const count = array[1]
  if (count === array[0].length) grow(array, count + 1)
  const elements = array[0]
  elements[count] = value
  array[1] = count + 1
  return undefined
}

function properties_of(value) {
  // The object with the own properties of a function or class.
  if (value[3] === undefined) value[3] = new_object(null)
  return value[3]
}

function function_set(value, key, element) {
  if (key === $key("name") || key === $key("length"))
    if (value[3] === undefined || own_entry(value[3], key) === MISSING) read_only(key, value)
  if (key === $key("__proto__")) return literal_prototype(value, element)
  if (key === $key("prototype")) {
    if ($is(value, CLASS)) read_only(key, value)
    function_prototype(value)
  }
  let holder = value
  while ($is(holder, CLASS)) {
    const others = holder[3]
    if (others !== undefined) {
      const at = find(others[1], others[2] * 2, key)
      if (at >= 0) {
        const old = others[1][at]
        if ($is(old, PROPERTY)) if (old[2] & 22) return property_set(old, key, element, value)
      }
    }
    if (holder[5] === undefined) break
    holder = holder[5]
  }
  return object_set(properties_of(value), key, element, value)
}

function insert(object, key, value) {
  // A new own property, after those that come before it in the order of enumeration.
  if (object[4] & 64) unsupported("builtin: a new member of a prototype of the standard library")
  const count = object[2]
  if (count * 2 === object[1].length) {
    const old = object[1]
    const wider = $new_array(count < 4 ? 8 : count * 4, undefined)
    for (let i = 0; i < count * 2; i++) wider[i] = old[i]
    object[1] = wider
  }
  const slots = object[1]
  let at = count * 2
  if ($is_integer(key)) {
    at = object[3] * 2
    while (at > 0) {
      if (slots[at - 2] < key) break
      at = at - 2
    }
    for (let i = count * 2 - 1; i >= at; i = i - 1) slots[i + 2] = slots[i]
    object[3] = object[3] + 1
  }
  slots[at] = key
  slots[at + 1] = value
  object[2] = count + 1
  return undefined
}

function define(target, key, value) {
  // An own property like the plain ones of its object, whatever is inherited.
  if (!$is(target, OBJECT)) {
    if ($is(target, CLASS)) if (key === $key("name")) rename_class(target, value)
    const others = properties_of(target)
    define(others, key, others[4] & 1 ? $make(PROPERTY, value, undefined, 0) : value)
    return undefined
  }
  const at = find(target[1], target[2] * 2, key)
  if (at < 0) return insert(target, key, value)
  target[1][at] = value
  return undefined
}

function define_hidden(target, key, value) {
  return define(target, key, $make(PROPERTY, value, undefined, 1))
}

function name_function(f, key) {
  const others = properties_of(f)
  if (own_entry(others, $key("name")) !== MISSING) return undefined
  const name = !is_symbol(key) ? key_name(key) : symbol_description(key) === undefined ? "" :
    join4("[", symbol_text(key), "]", "")
  if ($is(f, CLASS)) rename_class(f, name)
  return define_hidden(others, $key("name"), name)
}

function define_getter(target, key, getter, setter, flags) {
  const at = find(target[1], target[2] * 2, key)
  if (at >= 0) {
    const old = target[1][at]
    if ($is(old, PROPERTY)) if (old[2] & 2) {
      if (getter !== undefined) old[0] = getter
      if (setter !== undefined) old[1] = setter
      return undefined
    }
  }
  return define(target, key, $make(PROPERTY, getter, setter, flags | 2))
}

function define_setter(target, key, getter, setter, flags) {
  return define_getter(target, key, getter, setter, flags)
}

function delete_property(value, name) {
  const tag = $tag_of(value)
  if ($proxies()) if (tag === PROXY) {
    if (!proxy_delete(value, name)) trap_returned($key("deleteProperty"), name, "falsish", "")
    return 1
  }
  if (tag === OBJECT) return delete_own(value, name)
  if (tag === ARRAY) {
    if ($is_integer(name)) {
      if (value[3] & 4) not_deletable(name, value)
      if (name < value[1]) value[0][name] = HOLE
      return 1
    }
    return value[2] === undefined ? 1 : delete_own(value[2], name)
  }
  if (tag === FUNCTION || tag === CLASS) return value[3] === undefined ? 1 : delete_own(value[3], name)
  if (value === undefined || value === null) type_error("Cannot convert undefined or null to object")
  return 1
}

function receiver_text(value) {
  return is_object(value) && !is_symbol(value) ? outline(value) : to_text(value)
}

function not_deletable(key, object) {
  type_error(join4("Cannot delete property '", key_name(key), "' of ", outline(object)))
}

function delete_own(object, key) {
  const at = find(object[1], object[2] * 2, key)
  if (at < 0) return 1
  if (object[4] & 4) not_deletable(key, object)
  if ($is(object[1][at], PROPERTY)) if (object[1][at][2] & 8) not_deletable(key, object)
  return remove_entry(object, key, at)
}

function remove_entry(object, key, at) {
  const slots = object[1]
  const end = object[2] * 2 - 2
  for (let i = at - 1; i < end; i++) slots[i] = slots[i + 2]
  slots[end] = undefined
  slots[end + 1] = undefined
  object[2] = object[2] - 1
  if ($is_integer(key)) object[3] = object[3] - 1
  return 1
}

function own_property(value, key) {
  // The entry of an own property, or MISSING.
  const tag = $tag_of(value)
  if ($proxies()) if (tag === PROXY) return proxy_descriptor(value, key) === undefined ? MISSING : 1
  if (tag === OBJECT) {
    if (value[4] & 4096) if ($is_integer(key))
      return $below(key, value[1][1][2]) ? view_get(value[1][1], key) : MISSING
    return own_entry(value, key)
  }
  if (tag === ARRAY) {
    if ($is_integer(key)) return $below(key, value[1]) ? missing_hole(value[0][key]) : MISSING
    if (key === $key("length")) return value[1]
    return value[2] === undefined ? MISSING : own_entry(value[2], key)
  }
  if (tag === TEXT) {
    if ($is_integer(key)) return $below(key, value.length / 2) ? 1 : MISSING
    return key === $key("length") ? 1 : MISSING
  }
  if (tag === FUNCTION || tag === CLASS) {
    if (key === $key("name") || key === $key("length")) return 1
    if (key === $key("prototype")) return tag === CLASS || function_prototype(value) !== undefined ? 1 : MISSING
    return value[3] === undefined ? MISSING : own_entry(value[3], key)
  }
  if (value === undefined || value === null) type_error("Cannot convert undefined or null to object")
  return MISSING
}

function missing_hole(element) {
  return element === HOLE ? MISSING : element
}

function own_entry(object, key) {
  const at = find(object[1], object[2] * 2, key)
  return at < 0 ? MISSING : object[1][at]
}

function has_property(value, key) {
  if (!is_object(value)) type_error(join4("Cannot use 'in' operator to search for '", key_name(key), "' in ",
    to_text(value)))
  if ($proxies()) if ($is(value, PROXY)) return proxy_has(value, key)
  if (own_property(value, key) !== MISSING) return 1
  if ($is(value, OBJECT)) {
    let holder = value[0]
    while ($is(holder, OBJECT)) {
      if (own_entry(holder, key) !== MISSING) return 1
      holder = holder[0]
    }
    return holder === null ? 0 : object_member(key) !== undefined
  }
  return get(value, key) !== undefined
}

'''
