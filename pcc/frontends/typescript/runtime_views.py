"""Typed arrays, `ArrayBuffer` and `DataView`: their routines, and their classes in TypeScript.

The bytes are one text that changes in place. The first slot of such an object, with the private key `DATA`, holds
the text itself in an ArrayBuffer, and in the others a view: the text, the first byte, the count of elements, the
kind of the elements, and the ArrayBuffer once the program asks for it.
"""

KINDS = ("Int8Array", "Uint8Array", "Uint8ClampedArray", "Int16Array", "Uint16Array", "Int32Array", "Uint32Array",
         "Float32Array", "Float64Array", "BigInt64Array", "BigUint64Array")
SIZES = (1, 1, 1, 2, 2, 4, 4, 4, 8, 8, 8)

SOURCE = r'''
function view_size(kind) {
  return kind < 3 ? 1 : kind < 5 ? 2 : kind < 8 ? 4 : 8
}

function view_name(kind) {
  const names = ["Int8Array", "Uint8Array", "Uint8ClampedArray", "Int16Array", "Uint16Array", "Int32Array",
    "Uint32Array", "Float32Array", "Float64Array", "BigInt64Array", "BigUint64Array"]
  return names[kind]
}

function view_get(view, index) {
  if (!$below(index, view[2])) return undefined
  return read_number(view[0], view[3], view[1] + index * view_size(view[3]))
}

function read_number(bytes, kind, at) {
  if (kind > 8) {
    if ($bigints()) return read_bigint(bytes, kind, at)
    unsupported("bigint: 64-bit integers in a program without bigint values")
  }
  if (kind === 1 || kind === 2) return $text_get_u8(bytes, at)
  if (kind === 0) return $text_get_i8(bytes, at)
  if (kind === 3) return $text_get_i16(bytes, at)
  if (kind === 4) return $text_get_u16(bytes, at)
  if (kind === 5) return $text_get_i32(bytes, at)
  if (kind === 6) return $text_get_u32(bytes, at)
  return number(kind === 7 ? $text_get_f32(bytes, at) : $text_get_f64(bytes, at))
}

function element_value(kind, value) {
  // What an element of this kind holds for a value.
  if (kind < 7) return kind === 2 ? clamped(value) : to_int32(value)
  if (kind < 9) return as_float(to_number(value))
  if ($bigints()) return to_bigint(value)
  unsupported("bigint: 64-bit integers in a program without bigint values")
}

function view_set(view, index, value) {
  // The number is converted first, and a place outside of the array is ignored.
  const kind = view[3]
  const found = element_value(kind, value)
  if ($below(index, view[2])) write_number(view[0], kind, view[1] + index * view_size(kind), found)
  return undefined
}

function write_number(bytes, kind, at, value) {
  if (kind < 3) $text_set_u8(bytes, at, value)
  else if (kind < 5) $text_set_u16(bytes, at, value)
  else if (kind < 7) $text_set_u32(bytes, at, value)
  else if (kind === 7) $text_set_f32(bytes, at, value)
  else if ($bigints() && kind > 8) write_bigint(bytes, at, value)
  else $text_set_f64(bytes, at, value)
  return undefined
}

function clamped(value) {
  // To the nearest of 0 to 255, and to the even one of two.
  const found = to_number(value)
  if ($is_integer(found)) return found < 0 ? 0 : found > 255 ? 255 : found
  if (!$float_less($float(0), found)) return 0
  if (!$float_less(found, $float(255))) return 255
  const low = $integer_of_float(found)
  const rest = $float_subtract(found, $float_of_integer(low))
  if ($float_less(rest, $float(0.5))) return low
  return $float_less($float(0.5), rest) || low & 1 ? low + 1 : low
}

function bytes_of(count) {
  const found = $new_text(count)
  $fill_text(found, 0, count, 0)
  return found
}

function view_count(value, kind) {
  const found = value === undefined ? 0 : to_integer(value)
  if (!$is_integer(found) || found < 0 || found > 4294967296)
    range_error(concat("Invalid typed array length: ", to_text(value)))
  return found
}

function place_view(object, kind, bytes, start, count, buffer) {
  insert(object, DATA, [bytes, start, count, kind, buffer])
  object[4] = object[4] | 4096
  return object
}

function view_of(value) {
  if ($is(value, OBJECT)) if (value[4] & 4096) return value[1][1]
  type_error("this is not a typed array.")
}

function make_view(object, kind, source, offset, length) {
  const size = view_size(kind)
  if (!is_object(source)) {
    const count = view_count(source, kind)
    place_view(object, kind, bytes_of(count * size), 0, count, undefined)
    return undefined
  }
  if ($is(source, OBJECT)) if (source[4] & 8192) {
    const bytes = source[1][1]
    const start = offset === undefined ? 0 : to_integer(offset)
    if (!$is_integer(start) || start < 0) range_error("Start offset is too large:")
    if (start % size !== 0)
      range_error(join4("start offset of ", view_name(kind), " should be a multiple of ", integer_text(size)))
    let count = 0
    if (length === undefined) {
      if (bytes.length % size !== 0)
        range_error(join4("byte length of ", view_name(kind), " should be a multiple of ", integer_text(size)))
      if (start > bytes.length)
        range_error(join4("Start offset ", integer_text(start), " is outside the bounds of the buffer", ""))
      count = (bytes.length - start) / size
    } else {
      count = view_count(length, kind)
      if (start + count * size > bytes.length)
        range_error(concat("Invalid typed array length: ", integer_text(count)))
    }
    place_view(object, kind, bytes, start, count, source)
    return undefined
  }
  if ($is(source, OBJECT)) if (source[4] & 4096) {
    const from = source[1][1]
    place_view(object, kind, bytes_of(from[2] * size), 0, from[2], undefined)
    copy_view(object[1][1], 0, from)
    return undefined
  }
  const values = $is(source, ARRAY) ? source : array_from(undefined, source, undefined, undefined)
  const count = values[1]
  place_view(object, kind, bytes_of(count * size), 0, count, undefined)
  const view = object[1][1]
  for (let i = 0; i < count; i++) view_set(view, i, element(values, i))
  return undefined
}

function copy_view(view, at, from) {
  // All elements of another view, which can have the same bytes.
  if (at + from[2] > view[2]) range_error("offset is out of bounds")
  const size = view_size(view[3])
  if (view[3] === from[3] || size === 1 && view[3] < 2 && from[3] < 3) {
    $copy_text(view[0], view[1] + at * size, from[0], from[1], from[2] * size)
    return undefined
  }
  const count = from[2]
  const values = $new_array(count, 0)
  for (let i = 0; i < count; i++) values[i] = view_get(from, i)
  for (let i = 0; i < count; i++) view_set(view, at + i, values[i])
  return undefined
}

function view_set_all(self, source, offset) {
  const view = view_of(self)
  const at = offset === undefined ? 0 : to_integer(offset)
  if (!$is_integer(at) || at < 0) range_error("offset is out of bounds")
  if ($is(source, OBJECT)) if (source[4] & 4096) return copy_view(view, at, source[1][1])
  const values = array_like(source)
  if (at + values[1] > view[2]) range_error("offset is out of bounds")
  for (let i = 0; i < values[1]; i++) view_set(view, at + i, element(values, i))
  return undefined
}

function copy_part(made, object, start, count) {
  const view = view_of(object)
  return copy_view(view_of(made), 0, [view[0], view[1] + start * view_size(view[3]), count, view[3], undefined])
}

function view_class(object) {
  // What makes a result of the same class: the species that the constructor names, or else the class of the
  // program that made the typed array. It is undefined for a class of the library.
  if ($mentions(10)) {
    const constructor = get(object, $key("constructor"))
    if (is_object(constructor)) {
      const species = get(constructor, $symbol(10))
      if (!is_nothing(species)) return species
      if (has_property(constructor, $symbol(10))) unsupported("typed-array-species: a typed array whose class has no species")
    }
  }
  let holder = object[0]
  while ($is(holder, OBJECT)) {
    const found = own_entry(holder, BUILD)
    if (found !== MISSING) return found
    holder = holder[0]
  }
  return undefined
}

function link_view_class(f) {
  // A class that extends a typed array makes the results of `slice`, `map` and others.
  if (!$is(f[5], CLASS)) return undefined
  const above = f[5][3]
  if (above === undefined) return undefined
  if (!(above[4] & 4096)) return undefined
  const statics = properties_of(f)
  statics[4] = statics[4] | 4096
  insert(f[4], BUILD, f)
  return undefined
}

function new_view(object, count) {
  // A new typed array of the same class.
  const view = view_of(object)
  const maker = view_class(object)
  if (maker !== undefined) {
    const made = construct1(maker, count)
    if (view_of(made)[2] < count) type_error("Derived TypedArray constructor created an array which was too small")
    return made
  }
  return place_view(new_object(object[0]), view[3], bytes_of(count * view_size(view[3])), 0, count, undefined)
}

function part_of_view(object, start, count) {
  // A typed array with the same bytes.
  const view = view_of(object)
  const at = view[1] + start * view_size(view[3])
  const maker = view_class(object)
  if (maker !== undefined) return construct3(maker, view_buffer(object), at, count)
  return place_view(new_object(object[0]), view[3], view[0], at, count, view[4])
}

function view_field(object, index) {
  return view_of(object)[index]
}

function view_bytes(object) {
  const view = view_of(object)
  return view[2] * view_size(view[3])
}

function view_buffer(object) {
  const view = view_of(object)
  if (view[4] === undefined) {
    const buffer = construct1($error("ArrayBuffer"), 0)
    buffer[1][1] = view[0]
    view[4] = buffer
  }
  return view[4]
}

function fill_view(object, value, start, end) {
  const view = view_of(object)
  const kind = view[3]
  const size = view_size(kind)
  const found = element_value(kind, value)
  if (size === 1) {
    if (end > start) $fill_text(view[0], view[1] + start, end - start, found & 255)
    return object
  }
  for (let i = start; i < end; i++) write_number(view[0], kind, view[1] + i * size, found)
  return object
}

function reverse_view(object) {
  const view = view_of(object)
  $reverse_text_elements(view[0], view[1], view[2], view_size(view[3]))
  return object
}

function move_in_view(object, to, from, count) {
  const view = view_of(object)
  const size = view_size(view[3])
  if (count > 0) $copy_text(view[0], view[1] + to * size, view[0], view[1] + from * size, count * size)
  return object
}

function make_buffer(object, length) {
  const count = length === undefined ? 0 : to_integer(length)
  if (!$is_integer(count) || count < 0 || count > 8589934592) range_error("Array buffer allocation failed")
  insert(object, DATA, bytes_of(count))
  object[4] = object[4] | 8192
  return undefined
}

function buffer_bytes(value, name) {
  if ($is(value, OBJECT)) if (value[4] & 8192) return value[1][1]
  type_error(join4("Method ArrayBuffer.prototype.", name, " called on incompatible receiver ", receiver_text(value)))
}

function buffer_length(value, name) {
  return buffer_bytes(value, name).length
}

function buffer_part(made, source, start, count) {
  $copy_text(buffer_bytes(made, "slice"), 0, buffer_bytes(source, "slice"), start, count)
  return made
}

function is_buffer(value) {
  // 1 or 0, which is no boolean of the program.
  return $is(value, OBJECT) ? value[4] & 8192 ? 1 : 0 : 0
}

function is_view(value) {
  return $is(value, OBJECT) ? value[4] & 20480 ? true : false : false
}

function make_data_view(object, buffer, offset, length) {
  if (!is_buffer(buffer)) type_error("First argument to DataView constructor must be an ArrayBuffer")
  const size = buffer_length(buffer, "byteLength")
  const start = offset === undefined ? 0 : to_integer(offset)
  if (!$is_integer(start) || start < 0 || start > size)
    range_error(join4("Start offset ", to_text(offset), " is outside the bounds of the buffer", ""))
  const count = length === undefined ? size - start : to_integer(length)
  if (!$is_integer(count) || count < 0 || start + count > size)
    range_error(concat("Invalid DataView length ", to_text(length)))
  insert(object, DATA, [buffer_bytes(buffer, "slice"), start, count, 1, buffer])
  object[4] = object[4] | 16384
  return undefined
}

function data_view(value) {
  if ($is(value, OBJECT)) if (value[4] & 16384) return value[1][1]
  type_error("Receiver is not a DataView")
}

function data_field(object, index) {
  return data_view(object)[index]
}

function data_place(object, offset, size) {
  const view = data_view(object)
  const at = offset === undefined ? 0 : to_integer(offset)
  if (!$is_integer(at) || at < 0 || at + size > view[2]) range_error("Offset is outside the bounds of the DataView")
  return view[1] + at
}

function reversed(bytes, at, size) {
  const found = $new_text(8)
  for (let i = 0; i < size; i++) $set_text_byte(found, i, $text_byte(bytes, at + size - 1 - i))
  return found
}

function data_get(object, kind, offset, little) {
  const size = view_size(kind)
  const at = data_place(object, offset, size)
  const bytes = data_view(object)[0]
  return truthy(little) || size === 1 ? read_number(bytes, kind, at) : read_number(reversed(bytes, at, size), kind, 0)
}

function data_set(object, kind, offset, value, little) {
  const size = view_size(kind)
  const found = element_value(kind, value)
  const at = data_place(object, offset, size)
  const bytes = data_view(object)[0]
  write_number(bytes, kind, at, found)
  if (!truthy(little) && size > 1) $copy_text(bytes, at, reversed(bytes, at, size), 0, size)
  return undefined
}

function view_shown(bytes, start, count) {
  // The bytes of an ArrayBuffer, as `console.log` shows them.
  let found = "<"
  const some = count > 50 ? 50 : count
  for (let i = 0; i < some; i++) {
    const byte = $text_byte(bytes, start + i)
    const digits = concat(unit_text($text_byte("0123456789abcdef", (byte >> 4) * 2 + 1)),
      unit_text($text_byte("0123456789abcdef", (byte & 15) * 2 + 1)))
    found = join4(found, i === 0 ? "" : " ", digits, "")
  }
  if (count > 50) found = join4(found, " ... ", integer_text(count - 50), count > 51 ? " more bytes" : " more byte")
  return concat(found, ">")
}
'''

TYPED = r'''
function place(value, count, other) {
  // An index that counts from the end if it is negative, inside of 0 to `count`.
  if (value === undefined) return other
  const index = Math.trunc(Number(value)) || 0
  return index < 0 ? Math.max(count + index, 0) : Math.min(index, count)
}

class TypedArray {
  constructor() {}
  static from(source, change, receiver) {
    const values = Array.from(source, change, receiver)
    return new this(values)
  }
  static of(...items) { return new this(items) }

  get length() { return $view_field(this, 2) }
  get byteLength() { return $view_bytes(this) }
  get byteOffset() { return $view_field(this, 1) }
  get buffer() { return $view_buffer(this) }
  get [Symbol.toStringTag]() { return $view_name($view_field(this, 3)) }

  at(index) {
    const at = Math.trunc(Number(index)) || 0
    return this[at < 0 ? this.length + at : at]
  }
  set(source, offset) { $view_set_all(this, source, offset) }
  subarray(start, end) {
    const count = this.length, first = place(start, count, 0)
    return $part_of_view(this, first, Math.max(place(end, count, count) - first, 0))
  }
  slice(start, end) {
    const count = this.length, first = place(start, count, 0), size = Math.max(place(end, count, count) - first, 0)
    const found = $new_view(this, size)
    $copy_part(found, this, first, size)
    return found
  }
  fill(value, start, end) {
    const count = this.length
    return $fill_view(this, value, place(start, count, 0), place(end, count, count))
  }
  copyWithin(target, start, end) {
    const count = this.length, to = place(target, count, 0), from = place(start, count, 0)
    return $move_in_view(this, to, from, Math.min(place(end, count, count) - from, count - to))
  }
  indexOf(value, start) {
    if (typeof value !== "number" && typeof value !== "bigint") return -1
    const count = this.length
    for (let i = place(start, count, 0); i < count; i++) if (this[i] === value) return i
    return -1
  }
  lastIndexOf(value, start) {
    const count = this.length
    let i = arguments.length > 1 ? Math.trunc(Number(start)) || 0 : count - 1
    i = i < 0 ? count + i : Math.min(i, count - 1)
    for (; i >= 0; i--) if (this[i] === value) return i
    return -1
  }
  includes(value, start) {
    const count = this.length
    for (let i = place(start, count, 0); i < count; i++) if (Object.is(this[i], value) || this[i] === value) return true
    return false
  }
  join(separator) {
    const between = separator === undefined ? "," : String(separator), count = this.length, parts = []
    for (let i = 0; i < count; i++) parts.push(this[i])
    return parts.join(between)
  }
  toString() { return this.join() }
  forEach(call, receiver) {
    $need_function(call)
    for (let i = 0, count = this.length; i < count; i++) call.call(receiver, this[i], i, this)
  }
  map(call, receiver) {
    $need_function(call)
    const count = this.length, found = $new_view(this, count)
    for (let i = 0; i < count; i++) found[i] = call.call(receiver, this[i], i, this)
    return found
  }
  filter(call, receiver) {
    $need_function(call)
    const kept = []
    for (let i = 0, count = this.length; i < count; i++) {
      const value = this[i]
      if (call.call(receiver, value, i, this)) kept.push(value)
    }
    const found = $new_view(this, kept.length)
    for (let i = 0; i < kept.length; i++) found[i] = kept[i]
    return found
  }
  reduce(call, start) {
    $need_function(call)
    const count = this.length
    let i = 0, found = start
    if (arguments.length < 2) {
      if (count === 0) throw new TypeError("Reduce of empty array with no initial value")
      found = this[i++]
    }
    for (; i < count; i++) found = call(found, this[i], i, this)
    return found
  }
  reduceRight(call, start) {
    $need_function(call)
    let i = this.length - 1, found = start
    if (arguments.length < 2) {
      if (i < 0) throw new TypeError("Reduce of empty array with no initial value")
      found = this[i--]
    }
    for (; i >= 0; i--) found = call(found, this[i], i, this)
    return found
  }
  every(call, receiver) {
    $need_function(call)
    for (let i = 0, count = this.length; i < count; i++) if (!call.call(receiver, this[i], i, this)) return false
    return true
  }
  some(call, receiver) {
    $need_function(call)
    for (let i = 0, count = this.length; i < count; i++) if (call.call(receiver, this[i], i, this)) return true
    return false
  }
  findIndex(call, receiver) {
    $need_function(call)
    for (let i = 0, count = this.length; i < count; i++) if (call.call(receiver, this[i], i, this)) return i
    return -1
  }
  findLastIndex(call, receiver) {
    $need_function(call)
    for (let i = this.length - 1; i >= 0; i--) if (call.call(receiver, this[i], i, this)) return i
    return -1
  }
  find(call, receiver) { return this[this.findIndex(call, receiver)] }
  findLast(call, receiver) { return this[this.findLastIndex(call, receiver)] }
  reverse() { return $reverse_view(this) }
  sort(compare) {
    if (compare !== undefined) $need_function(compare)
    const values = Array.from(this)
    values.sort(compare === undefined ? (a, b) =>
      a < b ? -1 : a > b ? 1 : a !== a ? (b !== b ? 0 : 1) : b !== b ? -1 : a === 0 && b === 0 ? 1 / a - 1 / b : 0 : compare)
    for (let i = 0; i < values.length; i++) this[i] = values[i]
    return this
  }
  toReversed() { return this.slice().reverse() }
  toSorted(compare) { return this.slice().sort(compare) }
  with(index, value) {
    const at = Math.trunc(Number(index)) || 0, place = at < 0 ? this.length + at : at, found = Number(value)
    if (!(place >= 0 && place < this.length)) throw new RangeError("Invalid typed array index")
    const copy = this.slice()
    copy[place] = found
    return copy
  }
  *keys() { for (let i = 0; i < this.length; i++) yield i }
  *values() { for (let i = 0; i < this.length; i++) yield this[i] }
  *entries() { for (let i = 0; i < this.length; i++) yield [i, this[i]] }
  *[Symbol.iterator]() { for (let i = 0; i < this.length; i++) yield this[i] }
  toLocaleString() { $unsupported("builtin-method: the method 'toLocaleString' of a typed array") }
}
'''

KIND = r'''
class NAME extends TypedArray {
  static BYTES_PER_ELEMENT = SIZE
  get BYTES_PER_ELEMENT() { return SIZE }
  constructor(length, offset, count) {
    super()
    $make_view(this, INDEX, length, offset, count)
  }
}
'''

BUFFER = r'''
class ArrayBuffer {
  constructor(length, options) {
    if (options !== undefined && options !== null && options.maxByteLength !== undefined)
      $unsupported("builtin: an ArrayBuffer that can change its size")
    $make_buffer(this, length)
  }
  static isView(value) { return $is_view(value) }
  get byteLength() { return $buffer_length(this, "byteLength") }
  get maxByteLength() { return $buffer_length(this, "maxByteLength") }
  get resizable() { return false }
  get detached() { return false }
  get [Symbol.toStringTag]() { return "ArrayBuffer" }
  slice(start, end) {
    const count = $buffer_length(this, "slice")
    const place = (value, other) => {
      if (value === undefined) return other
      const index = Math.trunc(Number(value)) || 0
      return index < 0 ? Math.max(count + index, 0) : Math.min(index, count)
    }
    const first = place(start, 0), size = Math.max(place(end, count) - first, 0)
    return $buffer_part(new ArrayBuffer(size), this, first, size)
  }
  resize() { throw new TypeError("Method ArrayBuffer.prototype.resize called on incompatible receiver #<ArrayBuffer>") }
  transfer() { $unsupported("builtin-method: the method 'transfer' of an ArrayBuffer") }
  transferToFixedLength() { $unsupported("builtin-method: the method 'transferToFixedLength' of an ArrayBuffer") }
}
'''

DATA_VIEW = "class DataView {" + r'''
  constructor(buffer, offset, length) { $make_data_view(this, buffer, offset, length) }
  get buffer() { return $data_field(this, 4) }
  get byteOffset() { return $data_field(this, 1) }
  get byteLength() { return $data_field(this, 2) }
  get [Symbol.toStringTag]() { return "DataView" }
''' + "".join(f"""
  get{name[:-5]}(offset{", little" if size > 1 else ""}) {{
    return $data_get(this, {kind}, offset, {"little" if size > 1 else "true"})
  }}
  set{name[:-5]}(offset, value{", little" if size > 1 else ""}) {{
    $data_set(this, {kind}, offset, value, {"little" if size > 1 else "true"})
  }}""" for kind, (name, size) in enumerate(zip(KINDS, SIZES)) if kind != 2) + "\n}\n"


def class_source(name):
    if name == "TypedArray":
        return TYPED
    if name == "ArrayBuffer":
        return BUFFER
    if name == "DataView":
        return DATA_VIEW
    index = KINDS.index(name)
    return KIND.replace("NAME", name).replace("SIZE", str(SIZES[index])).replace("INDEX", str(index))
