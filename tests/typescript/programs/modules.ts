import start, { total, add, type Item, Kind as K, reset } from "./modules/state.ts"
import * as shapes from "./modules/shapes.ts"
import { isEven, limit } from "./modules/even.ts"
import { Square, side as length, state, again } from "./modules/index.ts"
import "./modules/effects.ts"

const item: Item = { price: 3 }
console.log(start, total, add(item), add(item), total, K.Large)
reset()
console.log(total, state.total(), again === add)
console.log(new Square(3).area(), new shapes.Circle(2).area(), shapes.names.join(), shapes.describe(new Square(1)), length)
console.log(isEven(7), isEven(10), limit)
