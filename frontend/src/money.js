export function parseAmount(value) {
  const trimmed = value.trim();
  if (!/^\d+(?:\.\d{1,2})?$/.test(trimmed)) return null;
  const [whole, fraction = ""] = trimmed.split(".");
  const normalizedWhole = whole.replace(/^0+(?=\d)/, "");
  return `${normalizedWhole}.${fraction.padEnd(2, "0")}`;
}

export function formatMoney(amount) {
  const value = String(amount);
  const unsigned = value.startsWith("-") ? value.slice(1) : value;
  const [whole, fraction = ""] = unsigned.split(".");
  const lastThree = whole.slice(-3);
  const leading = whole
    .slice(0, -3)
    .replace(/\B(?=(\d{2})+(?!\d))/g, ",");
  const grouped = leading ? `${leading},${lastThree}` : lastThree;
  return `Rs ${grouped}.${fraction.padEnd(2, "0").slice(0, 2)}`;
}
