// Functions with `new`, their prototypes, and what Object tells and changes about properties.
const log = (...values: any[]) => console.log(...values)
const caught = (f: () => unknown) => { try { return f() } catch (error) { return String(error) } }
function Point(this: any, x: number, y = 2) { this.x = x; this.y = y }
Point.prototype.sum = function () { return this.x + this.y }
Point.from = (x: number) => new (Point as any)(x)
const point = new (Point as any)(1), other = (Point as any).from(5)
log(point, other.sum(), point instanceof Point, point instanceof Function, Point.prototype.isPrototypeOf(other))
log(Object.keys(point), Object.keys(Point), Object.keys(Point.prototype), Object.getOwnPropertyNames(Point.prototype), typeof Point.prototype, Point.length, Point)
for (const name in point) log("in", name)

// Without `new`, with a result of its own, and with arguments beyond the registers.
function Self(this: any, value: any) { if (!(this instanceof Self)) return new (Self as any)(value); this.value = value }
function Other(this: any) { this.lost = 1; return { kept: 2 } }
function Number5(this: any) { this.kept = 3; return 5 }
function Many(this: any) { this.all = Array.prototype.slice.call(arguments) }
const make: any = Self
log(make(1), new make(2), new (Other as any)(), new (Number5 as any)(), new (Many as any)(1, 2, 3, 4, 5), new (Many as any)(...[6, 7]))
const arrow: any = () => 1
log(caught(() => new arrow()), caught(() => { const o: any = { m() {} }; new o.m() }), caught(() => { const n: any = 5; new n() }))

// Inheritance of functions, by functions and by classes.
function Animal(this: any, name: string) { this.name = name }
Animal.prototype.speak = function () { return this.name + " speaks" }
Animal.kingdom = "animals"
function Dog(this: any, name: string) { Animal.call(this, name); this.tricks = [] }
Dog.prototype = Object.create(Animal.prototype, { legs: { value: 4 } })
Object.setPrototypeOf(Dog, Animal)
Dog.prototype.speak = function () { return Animal.prototype.speak.call(this) + " loudly" }
const dog = new (Dog as any)("Rex")
log(dog, dog.speak(), dog instanceof Animal, dog instanceof Dog, (Dog as any).kingdom, Object.getPrototypeOf(Dog) === Animal, dog.legs)
class Cat extends (Animal as any) { lives = 9; constructor(name: string) { super(name + "!") } speak() { return super.speak() + " softly" } }
const cat: any = new Cat("Tom")
log(cat, cat.speak(), cat instanceof (Animal as any), (Cat as any).kingdom)
class Plain extends (Animal as any) {}
log(new (Plain as any)("plain"), Object.getPrototypeOf(Plain) === Animal)
class Cached { static all = new Map<string, Cached>(); id = ""; constructor(id: string) { const old = Cached.all.get(id); if (old) return old; this.id = id; Cached.all.set(id, this) } }
log(new Cached("a") === new Cached("a"), new Cached("b"))
function Empty(this: any) {}
Empty.prototype = { shared: 1, get twice() { return this.shared * 2 } }
const empty = new (Empty as any)(); empty.shared = 4
log(empty, empty.twice, new (Empty as any)().shared, empty instanceof Empty)

// Property descriptors.
const target: any = { plain: 1 }
Object.defineProperty(target, "fixed", { value: 2 })
Object.defineProperty(target, "computed", { get() { return this.plain + 1 }, enumerable: true, configurable: true })
Object.defineProperties(target, { a: { value: 3, writable: true, enumerable: true }, b: { value: 4, configurable: true } })
log(target, Object.getOwnPropertyDescriptors(target), Object.getOwnPropertyDescriptor(target, "none"))
log(caught(() => Object.defineProperty(target, "fixed", { value: 5 })), Object.defineProperty(target, "fixed", { value: 2 }) === target, caught(() => { delete target.fixed }), caught(() => { target.fixed = 1 }))
Object.defineProperty(target, "computed", { value: "now plain" }); Object.defineProperty(target, "plain", { enumerable: false }); Object.defineProperty(target, "b", { enumerable: true })
log(target, target.plain, delete target.b, Object.getOwnPropertyDescriptor(target, "computed"))
log(caught(() => Object.defineProperty(target, "c", { get: 1 as any })), caught(() => Object.defineProperty(target, "c", { value: 1, get() { return 1 } })), caught(() => Object.defineProperty(Object.preventExtensions({}), "c", {})))
log(Object.getOwnPropertyDescriptor([7], 0), Object.getOwnPropertyDescriptor([7], "length"), Object.getOwnPropertyDescriptor(Point, "name"), Object.getOwnPropertyDescriptor(Cat, "prototype")!.writable, Object.getOwnPropertyDescriptor("ab", 1))
const key = Symbol.iterator, symbols = Object.defineProperties({}, { [key]: { value: function* () { yield 1 } } }) as any
log([...symbols], Object.keys(symbols))
const base = { hello() { return "hello " + this.name } }, derived: any = Object.setPrototypeOf({ name: "me" }, base)
log(derived.hello(), Object.getPrototypeOf(derived) === base, caught(() => Object.setPrototypeOf(base, derived)), caught(() => Object.setPrototypeOf({}, 1 as any)))
const router: any = Object.setPrototypeOf(function router() { return "called" }, { handle() { return "handled by " + this() } })
log(router.handle(), router())
log(Array.prototype.map.call("ab", (unit: any) => unit + unit), Array.prototype.join.call({ length: 3, 0: "a", 2: "c" }, "-"), Array.prototype.indexOf.call({ length: 2, 1: 7 }, 7))
export {}
