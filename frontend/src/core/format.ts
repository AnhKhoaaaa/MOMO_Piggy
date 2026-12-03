/** Định dạng số theo vi-VN. Chỉ hiển thị — không tính toán nghiệp vụ ở đây. */

const nf = new Intl.NumberFormat("vi-VN");

/** 6000000 → "6.000.000" */
export const num = (n: number) => nf.format(Math.round(n));

/** 6000000 → "6.000.000 ₫" */
export const vnd = (n: number) => `${num(n)}\u00a0₫`;

/** 45500000 → "45,5 tr"; số nhỏ hơn 1 triệu giữ dạng đầy đủ */
export const shortVnd = (n: number) =>
  n >= 1_000_000 ? `${String(Math.round(n / 100_000) / 10).replace(".", ",")} tr` : vnd(n);

/** 261400000 → "261,4 triệu" */
export const million = (n: number, digits = 1) => {
  const v = Math.round((n / 1_000_000) * 10 ** digits) / 10 ** digits;
  return `${String(v).replace(".", ",")} triệu`;
};

/** 0.098 → "9,8%"; fractionDigits mặc định 1 */
export const pct = (r: number, fractionDigits = 1) =>
  `${(r * 100).toFixed(fractionDigits).replace(".", ",")}%`;

/** Dấu trừ đúng chuẩn chữ (U+2212) cho số âm */
export const signedPct = (r: number, fractionDigits = 1) =>
  r < 0 ? `−${pct(-r, fractionDigits)}` : pct(r, fractionDigits);

/** 6 → "6,0" */
export const dec = (n: number, fractionDigits = 1) => n.toFixed(fractionDigits).replace(".", ",");

/** Giữ lại chữ số từ chuỗi người dùng nhập */
export const digitsOnly = (v: string) => v.replace(/[^0-9]/g, "");

/** Hiển thị ngày ISO rõ nghĩa kể cả khi trình duyệt dùng ô ngày kiểu tháng/ngày. */
export function dateInVietnamese(value: string) {
  const match = /^([0-9]{4})-([0-9]{2})-([0-9]{2})$/.exec(value);
  if (!match) return "";
  const [, year, month, day] = match;
  return `${Number(day)} tháng ${Number(month)} năm ${year}`;
}

/** Định dạng lại ô nhập tiền khi người dùng gõ: "8000000" → "8.000.000" */
export const prettyInput = (v: string) => {
  const d = digitsOnly(v);
  return d ? num(Number(d)) : "";
};

export const parseVnd = (v: string) => {
  const d = digitsOnly(v);
  return d ? Number(d) : 0;
};
