// The property `constructor`, with which a function and its prototype refer to each other.
const log = (...values: any[]) => console.log(...values)
function Animal(this: any, name: string) { this.name = name }
function Dog(this: any, name: string) { Animal.call(this, name) }
Dog.prototype = Object.create(Animal.prototype, { constructor: { value: Dog, writable: true, configurable: true } })
function Cat(this: any, name: string) { Animal.call(this, name) }
Cat.prototype = { constructor: Cat, purrs: true }
const dog = new (Dog as any)("Rex"), cat = new (Cat as any)("Tom"), animal = new (Animal as any)("any")
log(dog, cat, animal, dog.constructor === Dog, dog.constructor.name, animal.constructor === Animal, new animal.constructor("other"))
for (const name in cat) log(name)
log(Object.keys(Dog.prototype), Object.keys(Cat.prototype), Object.getOwnPropertyNames(Animal.prototype), dog instanceof Animal, cat instanceof Animal)
export {}
