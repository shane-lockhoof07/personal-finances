// Rule text helpers, matching api/category_rules.py.

export const MATCH_TYPES = [
  { value: "starts_with", title: "Starts with" },
  { value: "contains", title: "Contains" },
  { value: "equals", title: "Is exactly" },
];

const MATCH_WORDS = { starts_with: "starts with", contains: "contains", equals: "is exactly" };

// Lower case, every run of non-letters/digits as one space.
export function normalizeVendor(text) {
  return (text || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
}

// A starting pattern for "make a rule for this vendor": the vendor text
// without trailing store numbers ("CORNER CAFE #1042" -> "corner cafe").
export function patternFor(vendor) {
  const words = normalizeVendor(vendor).split(" ").filter(Boolean);
  while (words.length > 1 && /\d/.test(words[words.length - 1])) words.pop();
  return words.join(" ");
}

export function matchWords(matchType) {
  return MATCH_WORDS[matchType] || matchType;
}

function money(value) {
  const n = Number(value);
  return `$${n.toLocaleString(undefined, { minimumFractionDigits: n % 1 ? 2 : 0, maximumFractionDigits: 2 })}`;
}

// "$10 to $50", "at least $10", "at most $50", or "".
export function amountRange(rule) {
  const min = rule.min_amount ?? null;
  const max = rule.max_amount ?? null;
  if (min !== null && max !== null) return `${money(min)} to ${money(max)}`;
  if (min !== null) return `at least ${money(min)}`;
  if (max !== null) return `at most ${money(max)}`;
  return "";
}

export function formatCard(value) {
  if (!value) return "";
  return value
    .replace("capone", "Capital One")
    .replace(/_/g, " ")
    .split(" ")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}
