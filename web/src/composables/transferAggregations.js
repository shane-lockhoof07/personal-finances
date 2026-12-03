// Shared aggregation helpers for the Income and Rent charts on the Big Money
// Transfers page. Both income and rent data share the same shape:
//   { "2025": { "January": 5000, "February": 5200, ... }, "2024": { ... } }
// so these pure functions work for either source object.

// Two-digit year suffix for a 4-digit year, e.g. 2025 -> "25".
function shortYear(year) {
  return String(year).slice(-2);
}

// Rolling sum of one value per month, walking back `count` months from the
// current month (inclusive). Crosses year boundaries. Returns oldest -> newest
// so `orderIndex` ascending matches left -> right on the chart.
//   data:       { "<year>": { "<MonthName>": number } }
//   monthNames: full month-name array, index 0 = January
//   count:      number of months in the window
// -> [{ label: "Jul 25", value, orderIndex }]
export function rollingByMonth(data, monthNames, count) {
  const n = Number(count);
  if (!data || !Number.isFinite(n) || n <= 0) return [];

  const now = new Date();
  const result = [];

  // i = 0 is the oldest month in the window, i = n-1 is the current month.
  for (let i = n - 1; i >= 0; i--) {
    const d = new Date(now.getFullYear(), now.getMonth() - i, 1);
    const year = d.getFullYear();
    const monthName = monthNames[d.getMonth()];
    const yearData = data[String(year)];
    const value =
      yearData && yearData[monthName] !== undefined
        ? Number(yearData[monthName])
        : 0;

    result.push({
      label: `${monthName.slice(0, 3)} ${shortYear(year)}`,
      value,
      orderIndex: n - 1 - i,
    });
  }

  return result;
}

// Sum of all 12 months for each year, from `startYear` through the latest year
// present in the data (or the current year, whichever is later).
//   data:       { "<year>": { "<MonthName>": number } }
//   monthNames: full month-name array
//   startYear:  first year to include
// -> [{ label: "2025", value, orderIndex }]
export function sumByYear(data, monthNames, startYear) {
  const start = Number(startYear);
  if (!data || !Number.isFinite(start)) return [];

  const dataYears = Object.keys(data)
    .map((y) => Number(y))
    .filter((y) => Number.isFinite(y));
  const currentYear = new Date().getFullYear();
  const endYear = Math.max(currentYear, ...dataYears, start);

  const result = [];
  for (let year = start; year <= endYear; year++) {
    const yearData = data[String(year)] || {};
    const value = monthNames.reduce((sum, monthName) => {
      const v = yearData[monthName];
      return sum + (v !== undefined ? Number(v) : 0);
    }, 0);

    result.push({
      label: String(year),
      value,
      orderIndex: year - start,
    });
  }

  return result;
}
