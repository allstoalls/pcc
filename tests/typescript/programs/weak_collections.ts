const a: any = { x: 1 }, b: any = [1, 2], f: any = () => 1
class C { #p = 3; get p() { return this.#p } }
const c: any = new C(), m = new WeakMap<any, any>([[a, 1], [b, "two"]]), s = new WeakSet<any>([a, C])
console.log(m.get(a), m.get(b), m.get(c), m.has(a), m.has(c), m.has(1 as any), m.get("x" as any), m.delete("x" as any), s.has(a), s.has(C), s.has(c))
console.log(m.set(c, { c }) === m, m.get(c).c === c, m.set(f, undefined).has(f), m.get(f), m.set(a, 2).get(a), m.delete(a), m.delete(a), m.get(a), s.has(a))
m.set(a, 1); console.log(a, b, f, c, C, Object.keys(a), Object.keys(b), JSON.stringify([a, b, c]), { ...a }, Object.assign({}, a), Reflect.ownKeys(a), Object.getOwnPropertySymbols(a), b.length, a.propertyIsEnumerable("x"))
for (const key in a) console.log(key)
for (const key in b) console.log(key)
const frozen = Object.freeze({ y: 1 }), two = new WeakMap(); m.set(frozen, "kept"); two.set(frozen, "other"); two.set(frozen, "again")
console.log(m.get(frozen), two.get(frozen), frozen, Object.isFrozen(frozen), m.delete(frozen), m.has(frozen), two.get(frozen))
const bare = Object.preventExtensions({}); m.set(bare, 1); console.log(Object.isFrozen(bare), m.get(bare), Object.keys(bare).length)
for (const wrong of [() => m.set(1, 1), () => s.add("x" as any), () => m.set(null, 1), () => (WeakMap as any)(), () => new WeakMap([1] as any), () => WeakMap.prototype.get.call({} as any, a), () => WeakMap.prototype.get.call("text" as any, a)]) try { wrong(); console.log("no error") } catch (error) { console.log(String(error)) }
console.log(m.delete(c), c) // The value refers to its key, which counting alone does not free.
class Cache extends WeakMap<object, number> { hits = 0; get(key: object) { this.hits++; return super.get(key) ?? -1 } }
const cache = new Cache([[a, 5]]); console.log(cache.get(a), cache.get(b), cache.hits, cache instanceof WeakMap, cache, m, s, Object.prototype.toString.call(m), typeof WeakMap, String(s), WeakMap.name)
const hidden = new WeakMap<Person, { name: string }>()
class Person { constructor(name: string) { hidden.set(this, { name }) } get name() { return hidden.get(this)!.name } }
console.log(new Person("Ada").name, [1, 2, 3].map((n) => new Person("p" + n).name).join())
const seen = new WeakSet<object>(), walk = (node: any): string => { if (typeof node !== "object" || node === null) return String(node); if (seen.has(node)) return "cycle"; seen.add(node); return "{" + Object.values(node).map(walk).join() + "}" }
const shared = { z: 1 }; console.log(walk({ shared, again: shared, list: [shared, 2] }))
const some: any[] = ["a", 1, true, {}, Symbol.iterator, null]; let calls = 0
console.log(some.map((x) => [x instanceof String, x instanceof Number, x instanceof Boolean].join()).join(" "), (calls++, some[0]) instanceof String, calls)
export {}
