class Animal {
  name: string
  static count = 0
  #secret = 42
  sound = "..."
  constructor(name: string) { this.name = name; Animal.count++ }
  speak() { return this.name + " says " + this.sound }
  get secret() { return this.#secret }
  set secret(v) { this.#secret = v }
  #hidden(x) { return x + this.#secret }
  reveal(x) { return this.#hidden(x) }
  static make(name) { return new this(name) }
  static { this.count = 100 }
  has(o) { return #secret in o }
}
class Dog extends Animal {
  sound = "woof"
  constructor(name, readonly age = 3) { super(name) }
  speak() { return super.speak() + "!" }
  get secret() { return super.secret + 1 }
}
class Puppy extends Dog {}
const cat = new Animal("cat"), dog = new Dog("rex"), puppy = new Puppy("bit", 1)
console.log(cat.speak(), dog.speak(), puppy.speak(), Dog.make("made").speak())
console.log(cat.secret, dog.secret, dog.reveal(1), dog.age, puppy.age, Animal.count, Dog.count)
cat.secret = 7
console.log(cat.secret, cat.reveal(3), cat.has(cat), cat.has({}))
console.log(dog instanceof Animal, cat instanceof Dog, puppy instanceof Dog, Dog.name, Animal.length, typeof Dog)
console.log(Object.keys(dog).join(), "speak" in dog, dog.hasOwnProperty("speak"))

class Stack<T> {
  private items: T[] = []
  push(x: T) { this.items.push(x); return this }
  pop() { return this.items.pop() }
  get size() { return this.items.length }
}
const stack = new Stack<number>().push(1).push(2)
console.log(stack.size, stack.pop(), stack.size)
class Vector {
  constructor(public x: number, public y: number) {}
  static zero = new Vector(0, 0)
  add(o: Vector) { return new Vector(this.x + o.x, this.y + o.y) }
  toString() { return `(${this.x}, ${this.y})` }
}
console.log(`${new Vector(1, 2).add(new Vector(3, 4))}`, String(Vector.zero))
abstract class Shape {
  abstract area(): number
  describe() { return "area " + this.area() }
}
class Square extends Shape {
  constructor(private side: number) { super() }
  area() { return this.side * this.side }
}
class Fixed extends Shape { area() { return 3 } }
console.log([new Square(3), new Fixed()].map((shape: Shape) => shape.describe()).join("; "))

class Parts { x = 1; ["y" + 1] = 2; static z; "q r" = 3; 5 = 6 }
console.log(Object.keys(new Parts()).join(), new Parts()["y1"], "z" in Parts)
const mixin = Base => class extends Base { extra() { return "extra " + this.speak() } }
console.log(new (mixin(Dog))("mix").extra(), new (class { v = 9 })().v)
class A { m() { return "A" } static s() { return "static A" } }
class B extends A { m() { return super.m() + "B" } static s() { return super.s() + "B" } }
console.log(new B().m(), B.s())
class Link { next: Link | null = null; constructor(public value) {} }
const list = new Link(1)
list.next = new Link(2)
list.next.next = new Link(3)
let sum = 0
for (let link: Link | null = list; link; link = link.next) sum += link.value
console.log(sum)
export {}
