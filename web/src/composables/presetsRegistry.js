// Single source of truth for the editable presets shown on the Settings page
// and in the per-page PresetEditDialog. Keys MUST match the backend
// DEFAULT_SETTINGS keys in finances-api/routers/settings.py exactly.
//
// `type` drives field formatting/parsing:
//   number | currency | percent  -> scalar number
//   numberList                    -> comma-separated list of numbers
//   colorList                     -> comma-separated list of hex colors
// Card order matches the nav drawer (App.vue): Spending Info,
// Categorize Transactions, Big Money Transfers, Net Worth, Budget — followed
// by the cross-page / app-wide cards that don't map to a single nav item.
export const PRESET_REGISTRY = [
  {
    page: "Spending Info",
    groups: [
      {
        component: "Past Months Financial Overview",
        presets: [
          { key: "spending.past12MonthsCount", label: "Months Shown", desc: "Number of previous completed months in the overview (also updates the title).", type: "number" }, // gitleaks:allow (a settings key, not a secret)
          { key: "spending.incomeCutoff", label: "Disposable/Extra Income Cutoff", desc: "Income up to this amount counts as disposable; above it is split into extra income.", type: "currency" },
        ],
      },
    ],
  },
  {
    page: "Categorize Transactions",
    groups: [
      {
        component: "Upload Transactions",
        presets: [
          { key: "cards.owned", label: "My Cards", desc: "Comma-separated list of the cards you own, shown in the Upload Transactions card dropdown.", type: "stringList" },
        ],
      },
    ],
  },
  {
    page: "Big Money Transfers",
    groups: [
      {
        component: "Income",
        presets: [
          { key: "income.rollingMonths", label: "Rolling Months (Income)", desc: "Number of months in the rolling income-by-month chart.", type: "number" },
          { key: "income.byYearStart", label: "Income By-Year Start", desc: "First year shown in the income-by-year chart.", type: "number" },
        ],
      },
      {
        component: "Rent",
        presets: [
          { key: "rent.rollingMonths", label: "Rolling Months (Rent)", desc: "Number of months in the rolling rent-by-month chart.", type: "number" },
          { key: "rent.byYearStart", label: "Rent By-Year Start", desc: "First year shown in the rent-by-year chart.", type: "number" },
        ],
      },
      {
        component: "Money Transfers",
        presets: [
          { key: "moneyTransfers.types", label: "Transfer Types", desc: "Comma-separated list of options in the transfer 'type' dropdown.", type: "stringList" },
          {
            key: "moneyTransfers.netMode",
            label: "Net Mode",
            desc: "Outflow: positive amounts are outflows, negative are inflows. Inflow: the reverse. Display only — stored values are unchanged.",
            type: "select",
            options: [
              { value: "outflow", title: "Net Outflow" },
              { value: "inflow", title: "Net Inflow" },
            ],
          },
        ],
      },
    ],
  },
  {
    page: "Net Worth",
    groups: [
      {
        component: "Retirement Calculator",
        presets: [
          { key: "retirement.currentInvestments", label: "Current Investments", desc: "Starting investment balance used in the forecast.", type: "currency" },
          { key: "retirement.monthlyContribution", label: "Monthly Contribution", desc: "Default monthly amount added to investments.", type: "currency" },
          { key: "retirement.rateOfReturn", label: "Rate of Return", desc: "Expected annual investment return.", type: "percent" },
          { key: "retirement.inflationRate", label: "Inflation Rate", desc: "Annual inflation assumption.", type: "percent" },
          { key: "retirement.withdrawalRate", label: "Withdrawal Rate", desc: "Safe withdrawal rate (e.g. the 4% rule).", type: "percent" },
          { key: "retirement.mortgage", label: "Mortgage", desc: "Default mortgage / housing asset value.", type: "currency" },
          { key: "retirement.foodMonthly", label: "Food (Monthly)", desc: "Monthly food budget in retirement.", type: "currency" },
          { key: "retirement.travelInternational", label: "Travel (International)", desc: "Annual international travel budget.", type: "currency" },
          { key: "retirement.travelDomestic", label: "Travel (Domestic)", desc: "Annual domestic travel budget.", type: "currency" },
          { key: "retirement.hobbies", label: "Hobbies", desc: "Annual hobbies budget.", type: "currency" },
          { key: "retirement.otherSpending", label: "Other Spending", desc: "Annual miscellaneous spending budget.", type: "currency" },
          { key: "retirement.buffer", label: "Buffer", desc: "Safety buffer applied to the retirement need.", type: "percent" },
        ],
      },
      {
        component: "Net Worth Prediction",
        presets: [
          { key: "prediction.monthlyContribution", label: "Monthly Contribution", desc: "Default monthly investment contribution for projections.", type: "currency" },
          { key: "prediction.returnRates", label: "Return Rate Scenarios", desc: "Comma-separated annual return rates to project (%).", type: "numberList" },
          { key: "prediction.endYear", label: "Projection End Year", desc: "Final year shown in the investment projection.", type: "number" },
          { key: "prediction.stockValueMultipliers", label: "Stock Value Multipliers", desc: "Comma-separated multiples of IPO value to model (e.g. 0.5 = 50%).", type: "numberList" },
          { key: "prediction.ipoShareValue", label: "Default IPO Share Value", desc: "Default share price at IPO for new stock entries.", type: "currency" },
          { key: "prediction.ipoYear", label: "Default IPO Year", desc: "Default IPO year for new stock entries.", type: "number" },
          { key: "prediction.annualStockGrowth", label: "Annual Stock Growth", desc: "Assumed annual growth rate for stock value projections.", type: "percent" },
        ],
      },
    ],
  },
  {
    page: "Budget",
    groups: [
      {
        component: "Budget",
        presets: [
          { key: "budget.smallCategoryThreshold", label: "Small Category Threshold", desc: "Budget categories below this amount are grouped together in the pie chart.", type: "currency" },
        ],
      },
    ],
  },
  {
    page: "Spending / Net Worth / Transfers",
    groups: [
      {
        component: "Year selectors",
        presets: [
          { key: "general.yearRangeStart", label: "Year Range Start", desc: "First year shown in year dropdowns across the app.", type: "number" },
        ],
      },
    ],
  },
  {
    page: "App-wide Colors",
    groups: [
      {
        component: "Palettes",
        presets: [
          { key: "colors.budgetPalette", label: "Budget Category Palette", desc: "Comma-separated hex colors used for budget categories.", type: "colorList" },
          { key: "colors.predictionScenarios", label: "Prediction Scenario Colors", desc: "Comma-separated hex colors for return-rate / stock scenarios.", type: "colorList" },
          { key: "colors.netWorthStacked", label: "Net Worth Stacked Colors", desc: "Comma-separated hex colors for the savings/investments chart.", type: "colorList" },
        ],
      },
    ],
  },
];

// Flat lookup of key -> preset metadata, derived once from the registry.
const PRESET_BY_KEY = {};
for (const card of PRESET_REGISTRY) {
  for (const group of card.groups) {
    for (const preset of group.presets) {
      PRESET_BY_KEY[preset.key] = preset;
    }
  }
}

export function getPreset(key) {
  return PRESET_BY_KEY[key];
}

export function presetsForKeys(keys) {
  return keys.map((k) => PRESET_BY_KEY[k]).filter(Boolean);
}

export function typeForKey(key) {
  return PRESET_BY_KEY[key]?.type || "number";
}

// Convert a stored value (number / array) into the string shown in a field.
export function toDisplay(value) {
  if (Array.isArray(value)) return value.join(", ");
  return value === null || value === undefined ? "" : String(value);
}

// Convert a field string back into the value sent to the backend.
export function fromDisplay(str, type) {
  if (type === "numberList") {
    return String(str)
      .split(",")
      .map((s) => Number(s.trim()))
      .filter((n) => !Number.isNaN(n));
  }
  if (type === "colorList" || type === "stringList") {
    return String(str)
      .split(",")
      .map((s) => s.trim())
      .filter((s) => s.length > 0);
  }
  if (type === "select") {
    // Stored verbatim as a string value (the chosen option).
    return str;
  }
  // scalar number
  return Number(str);
}
