const o: any = { b: 1, a: 2, 10: "ten", 2: "two", "with space": 3 }
console.log(Object.keys(o).join(), Object.values(o).join(), Object.entries(o).map(([k, v]) => k + "=" + v).join("&"))
o.c = 5; o["d" + 1] = 6; delete o.b; o.a++; o["a"] += 10; o.b = 7
console.log(Object.keys(o).join(), o.a, o.c, o.d1, o["2"], o[10], "a" in o, "zz" in o, "toString" in o)
const { a, c: renamed, zzz = "default", ...others } = o
console.log(a, renamed, zzz, Object.keys(others).join())

const x = 1, name = "n"
const p = { x, [name + 1]: 2, f() { return this.x }, get g() { return this.x * 10 }, set g(v) { this.x = v }, ...{ y: 7 } }
console.log(p.x, p.n1, p.f(), p.g, p.y)
p.g = 4
console.log(p.x, p.g, p.f(), Object.keys(p).join())
const q = p as any
console.log(q?.x, q?.q?.r, q.q?.r.s.t, q.f?.(), q.nope?.(1), null?.x, q?.["x"])
let u
u ??= 3; u ||= 4; u &&= 5
console.log(u, p.hasOwnProperty("x"), Object.hasOwn(p, "z"), p.toString(), p.valueOf() === p)
const copy = { ...p, x: 100 }
console.log(copy.x, copy.g, p.x, Object.assign({}, { a: 1 }, null, { b: 2, a: 3 }).a, Object.fromEntries([["k", 1]]).k)
function options({ a = 1, b: { c } = { c: 3 } } = {} as any) { return a + c }
console.log(options(), options({ a: 5 }), options({ b: { c: 10 } }), Object.isFrozen(Object.freeze({ a: 1 })))
const converted = { toString() { return "text" }, valueOf() { return 42 } } as any
console.log(`${converted}`, converted + 1, converted * 2, converted + "", [converted].join())
const large: any = {}
for (let i = 0; i < 50; i++) large["k" + i] = i
console.log(Object.keys(large).length, large["k49"], large.k7)
const count: any = {}
for (const word of "a b a c b a".split(" ")) count[word] = (count[word] || 0) + 1
console.log(Object.entries(count).map(e => e.join("=")).join(" "))

enum Color { Red, Green = 5, Blue, Name = "nm" }
const enum Flag { A = 1 << 3, B = A | 1 }
console.log(Color.Red, Color.Blue, Color[5], Color.Name, Object.keys(Color).join(), Flag.A, Flag.B)

const map = new Map<any, any>([["a", 1], ["b", 2]])
map.set("c", 3).set("a", 10).set(1, "one").set("1", "text").set(NaN, "nan").set(-0, "zero").delete("b")
console.log(map.size, map.get("a"), map.get(1), map.get("1"), map.get(NaN), map.get(0), map.get("zz"), map.has("b"))
for (const [k, v] of map) console.log(k, v)
const one = {}, two = {}, objects = new Map([[one, "one"], [two, "two"]])
console.log(objects.get(one), objects.get(two), objects.get({}))
const set = new Set<any>([1, 2, 2, 3, "3"])
for (const v of set) if (v < 3) { set.add(v + 10); set.delete(v) }
console.log(set.size, [...set].join(), set.has("3"), set.has(1), set instanceof Set)
export {}
