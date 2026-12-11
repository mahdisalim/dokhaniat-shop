export function asciiDigits(value) {
  const digits = '۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩';
  return String(value ?? '').replace(/[۰-۹٠-٩]/g, (digit) =>
    String(digits.indexOf(digit) % 10),
  );
}
