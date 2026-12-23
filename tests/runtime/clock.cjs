// Inherit the same test clock in the offline JavaScript CLI checks.
const offset = Number(process.env.UUT_TEST_CLOCK_DAYS || 0) * 86400000;
if (process.env.UUT_TEST_RUNTIME === '1' && offset) {
  const NativeDate = globalThis.Date;
  function ShiftedDate(...args) {
    if (!new.target) return new NativeDate(NativeDate.now() + offset).toString();
    return Reflect.construct(NativeDate, args.length ? args : [NativeDate.now() + offset], new.target);
  }
  Object.setPrototypeOf(ShiftedDate, NativeDate);
  ShiftedDate.prototype = NativeDate.prototype;
  ShiftedDate.now = () => NativeDate.now() + offset;
  globalThis.Date = ShiftedDate;
}
