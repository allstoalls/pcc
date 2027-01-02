"""Routines of the runtime: promises, their jobs and async functions.

    PROMISE   state, value, reactions, handled

The state is 0 while nothing is known, 1 with a value and 2 with an error. The
reactions are a list until the promise settles. `handled` is 1 once anything
waits for it.

A reaction is a TUPLE of a kind, three fields and the context in which it was made:

    0  target, f, g            what `then` was given; `target` is the promise that it returned
    1  promise, code           an async function that goes on with `code` and then settles `promise`
    2  collector, index        one element of `Promise.all` and its relatives

The global `job_queue` is a TUPLE of the list of jobs, the place of the first
one, the promises that failed while nothing waited for them, and the context.
A job is a TUPLE too: a reaction, the state and the value that it reacts to,
or UNREADY, a promise, an object and its method `then`, which the promise
follows, and the context.

The context is a value of the program. Each job runs with the one that its
reaction was made in, so it goes along with an async function.
"""

SOURCE = r'''
function new_promise() {
  return $make(PROMISE, 0, undefined, undefined, 0)
}

function is_promise(value) {
  if ($proxies()) if ($is(value, PROXY)) return proxy_inherits(value, $prototype("Promise"))
  return $is(value, PROMISE)
}

function add_job(job) {
  append(job_queue[0], job)
  return undefined
}

function run_jobs() {
  // What the program does after its last statement.
  const list = job_queue[0]
  const context = job_queue[3]
  while (job_queue[1] < list[1]) {
    const at = job_queue[1]
    const job = list[0][at]
    list[0][at] = HOLE
    job_queue[1] = at + 1
    if (at + 1 === list[1]) {
      job_queue[1] = 0
      list[1] = 0
    } else if (at >= 1000 && at * 2 > list[1]) drop_jobs(list, at + 1)
    if (job[0] === UNREADY) {
      job_queue[3] = job[4]
      follow_object(job[1], job[2], job[3])
    } else {
      job_queue[3] = job[0][4]
      react(job[0], job[1], job[2])
    }
  }
  job_queue[3] = context
  const failed = job_queue[2]
  for (let i = 0; i < failed[1]; i++) if (!failed[0][i][3]) uncaught(failed[0][i][1])
  failed[0] = $new_array(4, HOLE)
  failed[1] = 0
  return undefined
}

function drop_jobs(list, count) {
  // Move the waiting jobs to the start of the list.
  const left = list[1] - count
  for (let i = 0; i < left; i++) {
    list[0][i] = list[0][i + count]
    list[0][i + count] = HOLE
  }
  list[1] = left
  job_queue[1] = 0
  return undefined
}

function settle(promise, state, value) {
  if (promise[0] !== 0) return undefined
  const reactions = promise[2]
  promise[0] = state
  promise[1] = value
  promise[2] = undefined
  if (state === 2 && !promise[3]) append(job_queue[2], promise)
  if (reactions !== undefined)
    for (let i = 0; i < reactions[1]; i++) add_job($make(TUPLE, reactions[0][i], state, value))
  return undefined
}

function add_reaction(promise, reaction) {
  promise[3] = 1
  if (promise[0] !== 0) return add_job($make(TUPLE, reaction, promise[0], promise[1]))
  if (promise[2] === undefined) promise[2] = new_list()
  return append(promise[2], reaction)
}

function resolve_promise(promise, value) {
  // Settle the promise with a value, or let it follow an object that has a method `then`.
  if ($is(value, PROMISE)) {
    if ($identical(value, promise)) return fail_with_cycle(promise)
    return add_job($make(TUPLE, UNREADY, promise, value, undefined, job_queue[3]))
  }
  if (!is_object(value)) return settle(promise, 1, value)
  let then = undefined
  try {
    then = get(value, $key("then"))
  } catch (error) {
    return settle(promise, 2, error)
  }
  if (!$is(then, FUNCTION)) return settle(promise, 1, value)
  return add_job($make(TUPLE, UNREADY, promise, value, then, job_queue[3]))
}

function fail_with_cycle(promise) {
  try {
    type_error("Chaining cycle detected for promise #<Promise>")
  } catch (error) {
    settle(promise, 2, error)
  }
  return undefined
}

function follow_object(promise, object, then) {
  if (then === undefined) return add_reaction(object, $make(TUPLE, 0, promise, undefined, undefined, job_queue[3]))
  const once = $make(CELL, 0)
  try {
    call2(then, object, resolver(promise, once), rejecter(promise, once))
  } catch (error) {
    if (!once[0]) settle(promise, 2, error)
    once[0] = 1
  }
  return undefined
}

function resolver(promise, once) {
  return $make(FUNCTION, $code((self, value) => {
    if (!once[0]) {
      once[0] = 1
      resolve_promise(promise, value)
    }
    return undefined
  }), 1, $info("", 1), undefined)
}

function rejecter(promise, once) {
  return $make(FUNCTION, $code((self, error) => {
    if (!once[0]) {
      once[0] = 1
      settle(promise, 2, error)
    }
    return undefined
  }), 1, $info("", 1), undefined)
}

function react(reaction, state, value) {
  const kind = reaction[0]
  if (kind === 1) return async_step(reaction[1], reaction[2], state === 1 ? value : $make(THROWN, value))
  if (kind === 2) return collect(reaction[1], reaction[2], state, value)
  const f = state === 1 ? reaction[2] : reaction[3]
  const target = reaction[1]
  if (!$is(f, FUNCTION)) return state === 1 ? resolve_promise(target, value) : settle(target, 2, value)
  let result = undefined
  try {
    result = call1(f, undefined, value)
  } catch (error) {
    return settle(target, 2, error)
  }
  return resolve_promise(target, result)
}

function promise_from(value) {
  if ($is(value, PROMISE)) return value
  const found = new_promise()
  resolve_promise(found, value)
  return found
}

function start_async(code) {
  // Run an async function up to its first `await`.
  const promise = new_promise()
  async_step(promise, code, undefined)
  return promise
}

function async_step(promise, code, sent) {
  let step = undefined
  try {
    step = $call(code, sent)
  } catch (error) {
    return settle(promise, 2, error)
  }
  if ($is(step, FINISHED)) return resolve_promise(promise, step[0])
  const later = $make(TUPLE, 1, promise, step[1], undefined, job_queue[3])
  return add_reaction(promise_from(step[0]), later)
}

function new_promise_object(values) {
  const f = argument(values, 0)
  if (!$is(f, FUNCTION)) type_error(join4("Promise resolver ", brief(f), " is not a function", ""))
  const promise = new_promise()
  const once = $make(CELL, 0)
  try {
    call2(f, undefined, resolver(promise, once), rejecter(promise, once))
  } catch (error) {
    if (!once[0]) settle(promise, 2, error)
    once[0] = 1
  }
  return promise
}

function need_promise(value, name) {
  if (!$is(value, PROMISE))
    type_error(join4("Method Promise.prototype.", name, " called on incompatible receiver ", brief(value)))
  return undefined
}

function promise_then(self, f, g) {
  need_promise(self, "then")
  const target = new_promise()
  add_reaction(self, $make(TUPLE, 0, target, f, g, job_queue[3]))
  return target
}

function promise_catch(self, g) {
  return promise_then(self, undefined, g)
}

function promise_finally(self, f) {
  need_promise(self, "finally")
  if (!$is(f, FUNCTION)) return promise_then(self, f, f)
  const passes = $make(FUNCTION, $code((self, value) => {
    const last = promise_from(call0(f, undefined))
    return promise_then(last, $make(FUNCTION, $code((self) => value), 0, $info("", 0), undefined), undefined)
  }), 1, $info("", 1), undefined)
  const fails = $make(FUNCTION, $code((self, error) => {
    const last = promise_from(call0(f, undefined))
    return promise_then(last, $make(FUNCTION, $code((self) => throw_value(error)), 0, $info("", 0), undefined),
      undefined)
  }), 1, $info("", 1), undefined)
  return promise_then(self, passes, fails)
}

function promise_resolve(self, value) {
  return promise_from(value)
}

function promise_reject(self, error) {
  const found = new_promise()
  settle(found, 2, error)
  return found
}

function promise_with_resolvers(self) {
  const promise = new_promise()
  const once = $make(CELL, 0)
  const found = new_object(OBJECT_PROTOTYPE)
  define(found, $key("promise"), promise)
  define(found, $key("resolve"), resolver(promise, once))
  define(found, $key("reject"), rejecter(promise, once))
  return found
}

function promise_all(self, source) {
  return collected(source, 0)
}

function promise_all_settled(self, source) {
  return collected(source, 1)
}

function promise_any(self, source) {
  return collected(source, 2)
}

function promise_race(self, source) {
  return collected(source, 3)
}

function collected(source, mode) {
  // A collector is a TUPLE of the mode, the promise of the result, the list of parts and how many are missing.
  const promise = new_promise()
  const parts = new_list()
  const collector = $make(TUPLE, mode, promise, parts, 1)
  try {
    const items = iterate(source, undefined)
    let i = 0
    while (has_more(items, i)) {
      const part = promise_from(next_item(items, i))
      append(parts, undefined)
      collector[3] = collector[3] + 1
      add_reaction(part, $make(TUPLE, 2, collector, i, undefined, job_queue[3]))
      i = i + 1
    }
  } catch (error) {
    settle(promise, 2, error)
    return promise
  }
  count_part(collector)
  return promise
}

function collect(collector, index, state, value) {
  const mode = collector[0]
  const promise = collector[1]
  if (mode === 3 || mode === 0 && state === 2 || mode === 2 && state === 1)
    return state === 1 ? resolve_promise(promise, value) : settle(promise, 2, value)
  if (mode === 1) {
    const part = new_object(OBJECT_PROTOTYPE)
    define(part, $key("status"), state === 1 ? "fulfilled" : "rejected")
    define(part, state === 1 ? $key("value") : $key("reason"), value)
    collector[2][0][index] = part
  } else collector[2][0][index] = value
  return count_part(collector)
}

function count_part(collector) {
  const left = collector[3] - 1
  collector[3] = left
  if (left !== 0 || collector[0] === 3) return undefined
  if (collector[0] !== 2) return settle(collector[1], 1, collector[2])
  return settle(collector[1], 2, construct2($error("AggregateError"), collector[2], "All promises were rejected"))
}
'''
