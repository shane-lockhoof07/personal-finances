<template>
  <v-row align="center" justify="center">
    <v-col cols="12" md="12">
      <div>
        <h2 class="text-h6 text-sm-h5">
          Needed in Retirement (Current Dollars):
          {{ formatCurrencyForAxis(minCurrent) }} -
          {{ formatCurrencyForAxis(maxCurrent) }}, Needed in Retirement (2060
          Dollars): {{ formatCurrencyForAxis(minFuture) }} -
          {{ formatCurrencyForAxis(maxFuture) }}
        </h2>
      </div>
    </v-col>
  </v-row>
  <v-row class="fill-height">
    <v-col cols="12" md="12">
      <v-card elevation="16">
        <v-card-title class="d-flex align-center">
          <span>Assumptions</span>
          <v-spacer></v-spacer>
          <v-tooltip text="Edit preset defaults" location="top">
            <template v-slot:activator="{ props }">
              <v-btn
                v-bind="props"
                icon="mdi-pencil"
                size="small"
                variant="text"
                @click="openPresetDialog(retirementKeys, 'Edit Retirement Calculator Defaults')"
              ></v-btn>
            </template>
          </v-tooltip>
        </v-card-title>
        <v-card-text>
          <!-- A grid of labelled inputs, not a one-row table: the table was
               1,160px wide, so it scrolled sideways on every screen and its
               inputs were a few characters wide on a phone. -->
          <v-row dense>
            <v-col
              v-for="assumption in assumptions"
              :key="assumption.assumption"
              cols="6"
              sm="4"
              md="3"
              xl="2"
            >
              <v-text-field
                v-model="assumption.value"
                :label="assumption.assumption"
                variant="outlined"
                density="compact"
                type="number"
                inputmode="decimal"
                hide-details
                @input="recalculate"
                :prefix="shouldShowPrefix(assumption.assumption) ? '$' : ''"
              ></v-text-field>
            </v-col>
          </v-row>
        </v-card-text>
      </v-card>
    </v-col>
  </v-row>
  <v-row class="fill-height">
    <v-col cols="12" md="12">
      <v-card elevation="16">
        <v-card-title>
          <span>Retirement Needs</span>
        </v-card-title>
        <v-card-text>
          <v-data-table
            :headers="retirementNeeds.headers"
            :items="retirementNeeds.data"
            hide-default-footer
            items-per-page="-1"
          >
            <template v-slot:item.current_value="{ item }">
              <p>{{ formatCurrencyForAxis(item.current_value) }}</p>
            </template>
            <template v-slot:item.future_value="{ item }">
              <p>{{ formatCurrencyForAxis(item.future_value) }}</p>
            </template>
            <template v-slot:item.nest_egg="{ item }">
              <p>{{ formatCurrencyForAxis(item.nest_egg) }}</p>
            </template>
            <template v-slot:item.pmt="{ item }">
              <p :class="{ border: item.pmt < monthlyContribution }">
                {{ formatCurrencyForAxis(item.pmt) }}
              </p>
            </template>
          </v-data-table>
        </v-card-text>
      </v-card>
    </v-col>
  </v-row>
  <v-row class="fill-height">
    <v-col cols="12" md="12">
      <v-card elevation="16">
        <v-card-title>
          <span>Coast Needs</span>
        </v-card-title>
        <v-card-text>
          <v-data-table
            :headers="coastNeeds.headers"
            :items="coastNeeds.data"
            hide-default-footer
            items-per-page="-1"
          >
            <template
              v-for="key in Object.keys(coastNeeds.data[0] || {})"
              :key="key"
              v-slot:[`item.${key}`]="{ item }"
            >
              <template v-if="key !== 'row'">
                <p v-if="item[key].pmt > monthlyContribution" class="no-border">
                  {{ coastText(item[key]) }}
                </p>
                <p v-else class="border">
                  {{ coastText(item[key]) }}
                </p>
              </template>
              <template v-else>
                {{ item[key] }}
              </template>
            </template>
          </v-data-table>
        </v-card-text>
      </v-card>
    </v-col>
  </v-row>

  <PresetEditDialog
    v-model="presetDialog"
    :preset-keys="presetDialogKeys"
    :title="presetDialogTitle"
    @saved="onPresetsSaved"
  />
</template>

<script>
import { shortMoney } from '@/composables/chartFormat';
import ApiRequests from "@/api/requests";
import BaseLineChart from "@/components/BaseLineChart.vue";
import PresetEditDialog from "@/components/PresetEditDialog.vue";

export default {
  name: "RetirementCalculator",
  components: {
    BaseLineChart,
    PresetEditDialog,
  },
  props: {
    parentNetWorthData: {
      type: Object,
      default: () => ({}),
    },
  },
  data() {
    return {
      assumptions: [
        { assumption: "Current Investments", value: 50000 },
        { assumption: "Monthly Contribution", value: 1000 },
        { assumption: "Rate of Return (%)", value: 8 },
        { assumption: "Inflation Rate (%)", value: 2.5 },
        { assumption: "Withdrawal Rate (%)", value: 4 },
        { assumption: "Mortgage", value: 400000 },
        { assumption: "Food (Monthly)", value: 800 },
        { assumption: "Travel (International)", value: 5000 },
        { assumption: "Travel (Domestic)", value: 3000 },
        { assumption: "Hobbies", value: 5000 },
        { assumption: "Other Spending", value: 10000 },
        { assumption: "Buffer (%)", value: 20 },
      ],
      coastNeeds: { headers: [], data: [] },
      maxCurrent: null,
      maxFuture: null,
      minCurrent: null,
      minFuture: null,
      retirementNeeds: [],
      netWorthData: {},

      // Maps the assumptions-table label to its settings preset key.
      assumptionKeyMap: {
        "Current Investments": "retirement.currentInvestments",
        "Monthly Contribution": "retirement.monthlyContribution",
        "Rate of Return (%)": "retirement.rateOfReturn",
        "Inflation Rate (%)": "retirement.inflationRate",
        "Withdrawal Rate (%)": "retirement.withdrawalRate",
        Mortgage: "retirement.mortgage",
        "Food (Monthly)": "retirement.foodMonthly",
        "Travel (International)": "retirement.travelInternational",
        "Travel (Domestic)": "retirement.travelDomestic",
        Hobbies: "retirement.hobbies",
        "Other Spending": "retirement.otherSpending",
        "Buffer (%)": "retirement.buffer",
      },

      // PresetEditDialog state
      presetDialog: false,
      presetDialogKeys: [],
      presetDialogTitle: "",
    };
  },

  computed: {
    retirementKeys() {
      return Object.values(this.assumptionKeyMap);
    },

    // Horizontal table: each assumption name is a column header, with a single
    // row of value inputs beneath.
  },

  async mounted() {
    await this.loadPresets();
    await this.initializeCurrentInvestment();
    this.recalculate();
  },

  methods: {
    async loadPresets() {
      // Seed assumption defaults from saved settings; fall back to the
      // hardcoded literals in data() if the request fails.
      try {
        const response = await ApiRequests.getSettings();
        const values = response.data?.values || {};
        this.applyPresetValues(values);
      } catch (error) {
        console.error("Failed to load retirement presets:", error);
      }
    },

    // Apply a { key: value } map onto the assumptions table.
    applyPresetValues(values) {
      this.assumptions.forEach((item) => {
        const key = this.assumptionKeyMap[item.assumption];
        if (key && values[key] !== undefined && values[key] !== null) {
          item.value = values[key];
        }
      });
    },

    presetKeyForAssumption(assumption) {
      return this.assumptionKeyMap[assumption];
    },

    openPresetDialog(keys, title) {
      this.presetDialogKeys = keys;
      this.presetDialogTitle = title;
      this.presetDialog = true;
    },

    // Apply saved presets in place and re-run the forecast immediately.
    onPresetsSaved(updated) {
      this.applyPresetValues(updated);
      this.recalculate();
    },

    async getNetWorthData() {
      try {
        const response = await ApiRequests.getNetWorth();
        if (response && response.data) {
          this.netWorthData = response.data;
        }
      } catch (error) {
        console.error("Failed to get net worth data:", error);
      }
    },

    async initializeCurrentInvestment() {
      // First try parent data
      if (
        this.parentNetWorthData &&
        Object.keys(this.parentNetWorthData).length > 0
      ) {
        this.currentInvestments = this.getMostRecentInvestmentValue(
          this.parentNetWorthData
        );
        this.assumptions.find(
          (item) => item.assumption === "Current Investments"
        ).value = this.currentInvestments;
        return;
      }

      // Then try local data
      if (this.netWorthData && Object.keys(this.netWorthData).length > 0) {
        this.currentInvestments = this.getMostRecentInvestmentValue(
          this.netWorthData
        );
        this.assumptions.find(
          (item) => item.assumption === "Current Investments"
        ).value = this.currentInvestments;
        return;
      }

      // Finally, fetch from API if no data available
      await this.getNetWorthData();
      if (this.netWorthData && Object.keys(this.netWorthData).length > 0) {
        this.currentInvestments = this.getMostRecentInvestmentValue(
          this.netWorthData
        );
        this.assumptions.find(
          (item) => item.assumption === "Current Investments"
        ).value = this.currentInvestments;
      }
    },

    getMostRecentInvestmentValue(data) {
      const months = [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
      ];

      // Get all years sorted descending
      const years = Object.keys(data)
        .map((y) => parseInt(y))
        .sort((a, b) => b - a);

      if (years.length === 0) return 0;

      // Search through years from most recent to oldest
      for (const year of years) {
        const monthsData = data[year.toString()];
        if (!Array.isArray(monthsData) || monthsData.length === 0) continue;

        // Create a map of month name to investment value
        const monthMap = {};
        monthsData.forEach((monthData) => {
          monthMap[monthData.month] = monthData.investments || 0;
        });

        // Search through months from December to January for this year
        for (let i = months.length - 1; i >= 0; i--) {
          const month = months[i];
          if (monthMap[month] && monthMap[month] > 0) {
            return monthMap[month];
          }
        }
      }

      return 0;
    },

    async forecastRetirement() {
      const response = await ApiRequests.getRetirementForecast(
        this.assumptions
      );
      this.retirementNeeds = response.data;
      const currentValues = this.retirementNeeds.data.map(
        (item) => item.current_value
      );
      const futureValues = this.retirementNeeds.data.map(
        (item) => item.future_value
      );
      this.minCurrent = Math.min(...currentValues);
      this.maxCurrent = Math.max(...currentValues);
      this.minFuture = Math.min(...futureValues);
      this.maxFuture = Math.max(...futureValues);
    },

    async forecastCoast() {
      const response = await ApiRequests.getRetirementCoast(this.assumptions);
      this.coastNeeds = response.data;
    },

    recalculate() {
      this.forecastRetirement();
      this.forecastCoast();
      this.monthlyContribution = this.assumptions.find(
        (item) => item.assumption === "Monthly Contribution"
      )?.value;
    },

    formatCurrency(value) {
      return new Intl.NumberFormat("en-US", {
        maximumFractionDigits: 0,
      }).format(Math.round(value));
    },

    // "$1.19k/mo → $270k": the monthly payment, then the nest egg it builds.
    // An older server sends only its own text.
    coastText(cell) {
      if (cell.pv === undefined) return cell.text;
      return `${shortMoney(cell.pmt)}/mo → ${shortMoney(cell.pv)}`;
    },

    formatCurrencyForAxis(value) {
      return shortMoney(value);
    },

    shouldShowPrefix(assumption) {
      const monetaryFields = [
        "Monthly Contribution",
        "Current Investments",
        "Mortgage",
        "Food (Monthly)",
        "Travel (International)",
        "Travel (Domestic)",
        "Hobbies",
        "Other Spending",
      ];
      return monetaryFields.includes(assumption);
    },
  },

  watch: {
    parentNetWorthData: {
      handler(newVal) {
        if (newVal && Object.keys(newVal).length > 0) {
          this.initializeCurrentInvestment();
          this.recalculate();
        }
      },
      deep: true,
    },
  },
};
</script>

<style scoped>
.no-padding :deep {
  padding-top: 0px;
}

.v-row.flex-grow-1 {
  margin-bottom: 0px;
  margin-top: 0px;
}

.no-border :deep(.v-field fieldset) {
  border: 0 !important;
  padding: 4px 12px !important;
  text-align: center !important;
}

.border {
  border: 3px solid #4caf50 !important;
  border-radius: 8px !important;
  padding: 4px 4px !important;
  text-align: center !important;
  background-color: rgba(76, 175, 80, 0.05) !important;
}
</style>
