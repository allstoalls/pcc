// The time zone is UTC.
console.log(new Date(1e12), [new Date(0)], { d: new Date(NaN) }, Object.assign(new Date(0), { a: 1 }), Object.prototype.toString.call(new Date()))
class M extends Date { half() { return this.getTime() / 2 } }
const m = new M(10); console.log(m, m.half(), m instanceof Date, m + 1 === String(m) + 1, +m, JSON.stringify({ m, bad: new Date(NaN) }))
console.log(Math.abs(Date.now() - new Date().getTime()) < 1000, new Date(new Date(5)).getTime(), Date.UTC(99, 1), Date.UTC(2024), new Date(2024, 0, 31, 1, 2, 3, 4).toISOString(), Date.length)
const texts = ["2024", "2024-02", "2024-02-30", "2024-2-3", "2024-02-03T04:05", "2024-02-03T04:05:06.7Z", "2024-02-03T04:05:06.123456+05:30", "2024-02-03T24:00:00", "2024-02-03T24:00:01", "2024-02-03 04:05", "2024-02-03 04:05:06.5 +0200", "Tue, 02 Jan 2024 07:28:00 GMT", "Jan 2 2024", "2 Jan 2024 5:06 PM", "January 2, 2024 12:00 AM", "1/2/24", "1/2/2024 13:14:15", "13/2/2024", "2024/1/2", "Jan 5", "5/6", "Tue Jan 02 2024 07:28:00 GMT-0330 (X (Y) Z)", "2024-01-02T03:04:05 PST", "2024-01-02 03:04 EST", "Jan 2024", "x", "", "  2024-01-02 ", "+002024-01-02T00:00:00Z", "-000001-01-01T00:00:00Z", "-000000-01-01T00:00:00Z", "2024-01-02T3:04", "2024-01-02T03", "12:30 Jan 2 2024", "Jan 2 2024 25:00", "Jan 2 2024 12:00 +5", "Jan 2 2024 12:00 +5:30", "Jan 2 2024 12:00 +123456", "Jan 2 2024 12::30", "May 32 2024", "2024-01-02T03:04:05.1234567890Z", "1.2.2024", "Sat Jan 2 2024", "20240102", "99999999999 1 1"]
for (const text of texts) { const d = new Date(text); console.log(text, d.getTime(), Date.parse(text) === d.getTime()) }
for (const t of [0, -1, 1e12, 951782400000, -62135596800000, -62198755200001, 8.64e15, -8.64e15, 1704067199999, 1710054000000, 1710054000000 - 1, 1730613600000, 1730610000000]) {
  const d = new Date(t)
  console.log(d.toISOString(), d.toUTCString(), d.toDateString(), d.getFullYear(), d.getMonth(), d.getDate(), d.getHours(), d.getMinutes(), d.getSeconds(), d.getMilliseconds(), d.getDay(), d.getTimezoneOffset(), d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate(), d.getUTCHours(), d.getUTCMinutes(), d.getUTCSeconds(), d.getUTCMilliseconds(), d.getUTCDay(), d.toJSON())
  const local = new Date(d.getFullYear(), d.getMonth(), d.getDate(), d.getHours(), d.getMinutes(), d.getSeconds(), d.getMilliseconds())
  console.log(local.getTime() - t)
}
for (const [y, mo, da, h] of [[2024, 2, 10, 2], [2024, 10, 3, 1], [2024, 1, 29, 0], [0, 0, 1, 0], [99, 12, 0, 24], [2024, -1, 1, 0], [300000, 0, 1, 0], [NaN, 1, 1, 1]]) console.log(new Date(y, mo, da, h, 30).getTime())
const d: any = new Date(1e12)
console.log(d.setHours(1, 2), d.setMinutes(70), d.setSeconds(1, 2), d.setMilliseconds(-1), d.setDate(0), d.setMonth(13, 5), d.setFullYear(2000, 1, 29), d.setFullYear(2001), d.setUTCHours(0, 0, 0, 0), d.setUTCDate(31), d.setUTCMonth(1), d.setUTCFullYear(1999, 11, 31), d.setUTCMinutes(1, 2, 3), d.setUTCSeconds(59), d.setUTCMilliseconds(999), d.setTime(5), d.setHours(), d.setHours(1), d.setFullYear(2020), d.getYear())
console.log(new Date(2024, 0).getTime(), new Date("5" as any).getTime(), new Date(null as any).getTime(), new Date(undefined as any).getTime(), new Date(true as any).getTime(), new Date(8.64e15 + 1).getTime(), new Date({ valueOf() { return 7 } } as any).getTime(), new Date(1.9).getTime(), new Date(-1.9).getTime())
try { new Date(NaN).toISOString() } catch (error) { console.log(String(error)) }
console.log(new Date(2) > new Date(1), (new Date(5) as any) - 3, Object.getOwnPropertyNames(Date.prototype).length > 40, Date.prototype.setHours.length)
export {}
