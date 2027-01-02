const hidden = (key: string, value: any) => key === "b" ? undefined : typeof value === "number" ? value * 2 : value
console.log(JSON.stringify({ a: 1, b: 2, c: [1, { b: 3, d: 4 }], e: "x" }, hidden), JSON.stringify([1, 2], (key, value) => key === "0" ? undefined : value))
console.log(JSON.stringify({ a: 1, b: { a: 2, c: 3 }, 1: 5 }, ["a", "b", 1, "a"]), JSON.stringify({ a: [{ b: 1, c: 2 }] }, ["a", "c"], 2), JSON.stringify({ a: 1 }, null, 1), JSON.stringify({ a: 1 }, []))
console.log(JSON.stringify({ when: new Date(0), nested: { x: 1 } }, function (this: any, key, value) { return key === "when" ? [value, this[key] instanceof Date] : value }))
console.log(JSON.stringify(1, () => undefined), JSON.stringify("a", (key, value) => [key, value].length > 2 ? 0 : key === "" ? { inner: value } : value))
class Node1 { next: any }
const one: any = { name: "one" }; one.self = one
const two: any = { list: [{}] }; two.list[0].back = two
const three: any = { a: { b: { c: { d: { e: {} } } } } }; three.a.b.c.d.e.top = three.a
const four = new Node1(); four.next = new Node1(); four.next.next = four
const five: any = { a: { b: { c: {} } } }; five.a.b.c.x = five
const six: any = { a: { b: {} } }; six.a.b.x = six
const seven: any = Object.create(null); seven.me = [seven]
for (const item of [one, two, three, four, five, six, seven]) try { JSON.stringify(item) } catch (error: any) { console.log(error.name, error.message) }
one.self = two.list = three.a.b.c.d.e.top = four.next.next = five.a = six.a = seven.me = null
const shared = { z: 1 }
console.log(JSON.stringify({ a: shared, b: shared }))
console.log(JSON.parse('{"a":[1,2,{"b":3}],"c":"x","d":null}', (key, value) => typeof value === "number" ? value + 1 : key === "c" ? undefined : value))
const order: any[] = []
console.log(JSON.parse("[1,[2],{\"k\":3}]", function (key, value) { order.push(key); return value }), order.join("|"), JSON.parse("5", (key, value) => [key, value]))
console.log(JSON.parse('{"t":"1970-01-01T00:00:00.000Z"}', (key, value) => key === "t" ? new Date(value) : value).t.getTime())
export {}
