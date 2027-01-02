"""The module `pcc:system`, with which a library in TypeScript calls pcc's common runtime and other functions of C.

    call(name, parameters, result, ...values)   a function of C; the first three are texts in the source
    textOf(units, count)                        the text of the first `count` units in an ArrayBuffer
    argumentBytes()                             an ArrayBuffer with the name of the program and its arguments, each with
                                                a zero byte after it
    inspect(value, { depth })                   the text that `console.log` shows for a value
    format(...values)                           the text that `console.log` shows for its arguments
    runJobs()                                   run what waits for promises that are settled
    atEnd(f)                                    call `f` once the statements of the program and their jobs are done,
                                                or after the statements alone if its first file is CommonJS
    context(), setContext(value)                a value that what waits for a promise, such as the rest of an async function,
                                                finds again when it runs; `setContext` returns the one before
    platform, arch                              the target, with the names that Node.js gives them

The parameters are kinds with commas between them: `i8` to `i64` and `u8` to `u32` for whole numbers, `f32`, `f64`,
`address` for a number that is an address, and `bytes` for the first byte of a typed array, an ArrayBuffer or a
DataView, or null. Of a text `bytes` gives the units, each with its high byte first, and `textOf` reads that form; the
functions `pcc_units_*` of the runtime turn it into others. What follows `...` is passed as C passes it to a function with a variable number of arguments.
"""

SOURCE = r'''
function system_seal(self, object) {
  // Turn an object with a getter for each export into the namespace of a module.
  for (let i = 0; i < object[2]; i++) object[1][i * 2 + 1][2] = 26
  insert(object, $symbol(4), $make(PROPERTY, "Module", undefined, 13))
  object[4] = object[4] | 65538
  return object
}

function system_common(self, value, names) {
  // The namespace of a CommonJS file. Its default export is the value, the others are what the value has now.
  const found = new_object(null)
  for (let i = 0; i < names[1]; i++) {
    const key = to_key(names[0][i])
    let element = value
    if (key !== $key("default"))
      element = is_object(value) && own_property(value, key) !== MISSING ? get(value, key) : undefined
    insert(found, key, $make(PROPERTY, element, undefined, 24))
  }
  insert(found, $symbol(4), $make(PROPERTY, "Module", undefined, 13))
  found[4] = 65538
  return found
}

function system_run_jobs(self) {
  return run_jobs()
}

function system_context(self) {
  return job_queue[3]
}

function system_set_context(self, value) {
  const before = job_queue[3]
  job_queue[3] = value
  return before
}

function system_at_end(self, f) {
  if (!$is(f, FUNCTION)) type_error(concat(brief(f), " is not a function"))
  append(end_calls, f)
  return undefined
}

function run_end() {
  for (let i = 0; i < end_calls[1]; i++) {
    call0(end_calls[0][i], undefined)
    run_jobs()
  }
  return undefined
}

function system_whole(value) {
  const found = to_integer(value)
  if (!$is_integer(found)) if ($float_less(float_size(found), $float(4611686018427387904)))
    return $integer_of_float(found)
  if (!$is_integer(found)) range_error(concat("not a whole number for a function of C: ", to_text(value)))
  return found
}

function system_float(value) {
  return as_float(to_number(value))
}

function system_holder(value) {
  // The text with the bytes, or 0.
  if (is_nothing(value)) return 0
  if ($is_text(value)) return value
  if (is_buffer(value)) return value[1][1]
  if ($is(value, OBJECT)) if (value[4] & 20480) return value[1][1][0]
  type_error(concat(brief(value), " has no bytes for a function of C"))
}

function system_keep(holder) {
  // The bytes live at least until here.
  if ($is_text(holder)) $keep(holder)
  return undefined
}

function system_text(self, units, count) {
  const size = system_whole(count) * 2
  const from = system_holder(units)
  if (!is_buffer(units) || size < 0 || size > from.length) range_error("textOf reads units of an ArrayBuffer")
  const found = $new_text(size)
  $copy_text(found, 0, from, 0, size)
  return found
}

function system_arguments(self) {
  const buffer = construct1($error("ArrayBuffer"), 0)
  buffer[1][1] = $arguments()
  return buffer
}

function system_address(value, holder) {
  if ($is_integer(holder)) return 0
  if ($is_text(value)) return $text_address(value)
  return $text_address(holder) + (is_buffer(value) ? 0 : value[1][1][1])
}
'''
