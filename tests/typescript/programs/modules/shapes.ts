import { side } from "./index.ts"
console.log("shapes runs", typeof side)
export class Square {
  constructor(public size = side) {}
  area() { return this.size * this.size }
}
export class Circle extends Square { area() { return super.area() * 3 } }
export const names = [Square, Circle].map(c => c.name)
export default function (shape) { return "default " + shape.area() }
export const describe = shape => "area " + shape.area()
