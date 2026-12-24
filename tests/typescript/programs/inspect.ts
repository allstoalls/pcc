// The text of `console.log` for objects, arrays, functions and classes.
class Point { x = 1; #hidden = 2; get half() { return this.x / 2 } move() {} }
class Child extends Point { y = new Point() }
class Named { static name = "Renamed"; static count = 1 }
function plain(a: number) {}
const arrow = () => 1

console.log({ a: 1, b: "x", c: true, d: null, e: undefined, f: -0, g: 1.5 }, [], {}, [[]], [{}])
console.log({ "a-b": 1, 2: "two", 1: "one", $x: 1, _y: 2, "": 3 }, { a: { b: { c: { d: 1 } } } }, [[[[1]]]])
console.log(["it's", "a\"b'c", "`'\"", "\t\n\x01\\\ud800"], "it's")
console.log(new Point(), new Child(), new (class {})(), Point, Child, class {}, Named, new Named())
console.log(plain, arrow, () => 1, { plain, method() {}, inner: () => 1 }, plain.bind(null), Math.max)
console.log({ get a() { return 1 }, set a(v) {}, get b() { return 1 }, set c(v) {} })
console.log([1, , 3], [, ,], Object.assign([1, 2], { key: "z" }), Object.create(null), Object.create(new Point()))
console.log(new Map<any, any>([["a", 1], ["b", { x: 1 }]]), new Set([1, "a", [1]]), new Map(), new Set())
console.log(Array.from({ length: 101 }, (_, i) => i * i), ["a", "bb", "ccc", "d", "e", "f", "中文"])
console.log({ long: "a".repeat(100), lines: ["b".repeat(70) + "\n" + "c".repeat(20)] })
console.log([{ id: 1, name: "first" }, { id: 2, name: "second" }, { id: 3, name: "third" }])
const ring: any = { name: "ring" }
ring.self = ring
ring.list = [ring, { ring }]
console.log(ring)
ring.self = ring.list = null
console.log("%s is %d and %i, %f%% %j %O", "Bob", 42.5, 42.9, "1.5", { a: [1] }, { b: { c: {} } }, "rest", { z: 1 })
console.log("100%", 1, "%s", new Point(), "%x")

// Texts of JSON.
class Dated { toJSON(key: string) { return "date " + key } }
console.log(JSON.stringify({ a: undefined, b: arrow, c: [undefined, arrow, NaN], d: new Dated(), e: "\u2028\x01\"\ud800" }))
console.log(JSON.stringify({ a: [1, { b: 2 }], c: {}, d: [] }, null, 2), JSON.stringify([1, [2]], null, "--"))
console.log(JSON.parse(' {"b": [1, -2.5e3, true, null], "a": "\\u0041\\n", "1": {}, "a": "last"} '))
for (const text of ["", "[1,]", "{'a': 1}", "[1 2]", '"a', "01", "tru", "nope", '{"a":1}\n x', '{"a": [1, 2, 3, x, 4, 5, 6]}']) {
  try {
    console.log(JSON.parse(text))
  } catch (error) {
    console.log(error.name + ": " + error.message)
  }
}

// Objects that say how to iterate over them.
class Range {
  constructor(public from: number, public to: number) {}
  [Symbol.iterator]() {
    let next = this.from
    return { next: () => next < this.to ? { value: next++, done: false } : { value: undefined, done: true } }
  }
}
console.log([...new Range(1, 5)], Math.max(...new Range(3, 9)), Array.from(new Range(0, 2)))
const [head, , ...tail] = new Range(5, 10)
const steps = [1, 2, 3][Symbol.iterator]()
console.log(head, tail, steps.next(), [...steps], [..."a😀"[Symbol.iterator]()], Symbol.iterator in [])
const key = "made" + 1
const made = { [key]() {}, [key + "x"]: () => 1, [Symbol.iterator]() {}, [key + "c"]: class {} }
console.log(made, made[key].name, Math.sqrt(2), Math.sqrt(16))

export {}
