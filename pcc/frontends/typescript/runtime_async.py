"""Async generators and the iterators of `for await`.

The first slot of the object of an async generator, with the private key `DATA`, holds a TUPLE of the code that goes
on, the state and the requests that wait: lists of the kind (0 `next`, 1 `return`, 2 `throw`), the value and the
promise. The state is 0 before the start, 2 while the generator runs or waits for a promise, and else 1.
What a `yield` gives is a TUPLE, to tell it from the value of an `await`.
"""

SOURCE = r'''
function new_async_generator(code) {
  const object = construct0($error("AsyncGenerator"))
  insert(object, DATA, $make(TUPLE, code, 0, new_list()))
  object[4] = object[4] | 2048
  return object
}

function async_request(self, kind, value, name) {
  const promise = new_promise()
  const state = $is(self, OBJECT) ? self[4] & 2048 ? self[1][1] : undefined : undefined
  if (state === undefined) {
    settle(promise, 2, construct1($error("TypeError"), join4("Method [AsyncGenerator].prototype.", name,
      " called on incompatible receiver ", receiver_text(self))))
    return promise
  }
  append(state[2], $make(TUPLE, kind, value, promise))
  if (state[1] !== 2) async_run(state)
  return promise
}

function async_run(state) {
  // Work on the requests until the generator has to wait.
  while (state[2][1] > 0) {
    const request = state[2][0][0]
    const kind = request[0]
    const code = state[0]
    if (code === undefined || state[1] === 0 && kind !== 0) {
      state[0] = undefined
      state[1] = 1
      if (kind === 1) {
        state[1] = 2
        return async_wait(request[1], state, undefined)
      }
      async_answer(state, kind === 0 ? 1 : 2, kind === 0 ? undefined : request[1], true)
    } else {
      const sent = kind === 0 ? request[1] : kind === 1 ? $make(RETURNED, request[1]) : $make(THROWN, request[1])
      if (!async_go(state, code, sent)) return undefined
    }
  }
  return undefined
}

function async_go(state, code, sent) {
  // Run the body to its next `yield` or to its end and give 1, or to an `await` and give 0.
  let step = undefined
  state[0] = undefined
  state[1] = 2
  try {
    step = $call(code, sent)
  } catch (error) {
    state[1] = 1
    async_answer(state, 2, error, true)
    return 1
  }
  if ($is(step, FINISHED)) {
    state[1] = 1
    async_answer(state, 1, step[0], true)
    return 1
  }
  if ($is(step[0], TUPLE)) {
    state[0] = step[1]
    state[1] = 1
    async_answer(state, 1, step[0][0], false)
    return 1
  }
  async_wait(step[0], state, step[1])
  return 0
}

function async_wait(value, state, code) {
  return add_reaction(promise_from(value),
    $make(TUPLE, 0, new_promise(), async_resume(state, code, 1), async_resume(state, code, 2), job_queue[3]))
}

function async_resume(state, code, how) {
  return $make(FUNCTION, $code((self, value) => {
    if (code === undefined) {
      state[1] = 1
      async_answer(state, how, value, true)
      async_run(state)
    } else if (async_go(state, code, how === 1 ? value : $make(THROWN, value))) async_run(state)
    return undefined
  }), 1, $info("", 1), undefined)
}

function async_answer(state, how, value, done) {
  const list = state[2]
  const promise = list[0][0][2]
  const left = list[1] - 1
  for (let i = 0; i < left; i++) list[0][i] = list[0][i + 1]
  list[0][left] = HOLE
  list[1] = left
  return settle(promise, how, how === 1 ? iterator_result(value, done) : value)
}

function iterator_result(value, done) {
  const found = new_object(OBJECT_PROTOTYPE)
  define(found, $key("value"), value)
  define(found, $key("done"), done)
  return found
}

function async_open(source, name) {
  // What a `for await` takes its values from.
  const method = get(source, $symbol(1))
  if (is_nothing(method)) {
    if (!is_iterable(source)) type_error(concat(name, " is not async iterable"))
    return construct1($error("SyncSteps"), iterate(source, name))
  }
  const iterator = call0(method, source)
  if (!is_object(iterator)) type_error("Result of the Symbol.asyncIterator method is not an object")
  return construct2($error("AsyncSteps"), iterator, get(iterator, $key("next")))
}

function async_delegate(source, name) {
  // The iterator of a `yield*` in an async generator.
  const method = get(source, $symbol(1))
  if (!is_nothing(method)) {
    const iterator = call0(method, source)
    if (!is_object(iterator)) type_error("Result of the Symbol.asyncIterator method is not an object")
    return construct2($error("AsyncDelegate"), iterator, false)
  }
  if (!is_iterable(source)) type_error("undefined is not a function")
  return construct2($error("AsyncDelegate"), source, true)
}

function async_delegated(source, sent) {
  // What the generator has to wait for.
  const value = $is(sent, THROWN) || $is(sent, RETURNED) ? sent[0] : sent
  return call2(get(source, $key("ask")), source, $is(sent, THROWN) ? 2 : $is(sent, RETURNED) ? 1 : 0, value)
}

function async_reply(source, reply) {
  // TUPLE with a value to pass on, CELL with the value of the whole expression, or RETURNED.
  if ($is(reply, THROWN)) throw_value(reply[0])
  const mode = get(source, $key("mode"))
  if (mode === 3) return $make(RETURNED, reply)
  if (mode !== 5) check_result(reply)
  if (mode > 3) type_error("The iterator does not provide a 'throw' method.")
  const done = truthy(get(reply, $key("done")))
  const value = get(reply, $key("value"))
  if (!done) return $make(TUPLE, value)
  return mode === 1 ? $make(RETURNED, value) : $make(CELL, value)
}

function is_iterable(source) {
  if ($is(source, OBJECT)) return !is_nothing(get(source, $symbol(0)))
  return $is(source, ARRAY) || $is(source, ITERATOR) || $is(source, MAP) || $is_text(source)
}

function check_result(value) {
  if (!is_object(value)) type_error(join4("Iterator result ", to_text(value), " is not an object", ""))
  return value
}

function more_of(source, index) {
  return has_more(source, index) ? true : false
}
'''

CLASSES = {"AsyncGenerator": r'''
class AsyncGenerator {
  constructor() {}
  next(value) { return $async_request(this, 0, value, "next") }
  return(value) { return $async_request(this, 1, value, "return") }
  throw(error) { return $async_request(this, 2, error, "throw") }
  [Symbol.asyncIterator]() { return this }
  get [Symbol.toStringTag]() { return "AsyncGenerator" }
}
''', "AsyncSteps": r'''
class AsyncSteps {
  constructor(source, next) {
    this.source = source
    this.step = next
  }
  next() { return this.step.call(this.source) }
  check(result) { return $check_result(result) }
  end(failed) {
    // The promise of the method `return` in a list, if there is one. An error is lost after another one.
    try {
      const method = this.source.return
      return method === undefined || method === null ? undefined : [method.call(this.source)]
    } catch (error) {
      if (!failed) throw error
    }
  }
}
''', "AsyncDelegate": r'''
class AsyncDelegate {
  // The mode is the kind of the last request, 3 for a `return` that the source does not have, and 4 or 5 for a
  // `throw` that it does not have: 4 if the source is closed instead.
  constructor(source, sync) {
    this.source = sync ? source[Symbol.iterator]() : source
    this.step = this.source.next
    this.sync = sync
    this.mode = 0
  }
  ask(kind, value) {
    const source = this.source
    let result
    this.mode = kind
    if (kind === 0) result = this.step.call(source, value)
    else {
      const method = kind === 1 ? source.return : source.throw
      if (method === undefined || method === null) {
        if (this.sync) return kind === 1 ? { value, done: true } : Promise.reject(value)
        this.mode = kind === 1 ? 3 : 5
        if (kind === 1) return value
        const end = source.return
        if (end === undefined || end === null) return undefined
        this.mode = 4
        return end.call(source)
      }
      result = method.call(source, value)
    }
    if (!this.sync) return result
    $check_result(result)
    const done = result.done
    return Promise.resolve(result.value).then((value) => ({ value, done }))
  }
}
''', "SyncSteps": r'''
class SyncSteps {
  constructor(source) {
    this.source = source
    this.place = 0
  }
  next() {
    let more = false, value
    try {
      more = $more_of(this.source, this.place)
      if (more) value = $next_item(this.source, this.place++)
    } catch (error) {
      return Promise.reject(error)
    }
    return Promise.resolve(value).then((value) => ({ value, done: !more }))
  }
  check(result) { return result }
  end(failed) {
    try {
      $close_iterator(this.source)
    } catch (error) {
      return failed ? undefined : [Promise.reject(error)]
    }
    return [Promise.resolve(undefined).then((value) => ({ value, done: true }))]
  }
}
'''}
