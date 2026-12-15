<template>
  <v-row no-gutters align="center">
    <v-col cols="12" sm="12" md="12">
      <v-tabs
        v-model="tab"
        bg-color="#ccccccff"
        height="56"
        :show-arrows="isMobile"
        :center-active="!isMobile"
      >
        <v-tab value="net_worth">Net Worth</v-tab>
        <v-tab value="net_worth_prediction">{{ isMobile ? 'Prediction' : 'Net Worth Prediction' }}</v-tab>
        <v-tab value="retirement_calculator">{{ isMobile ? 'Retirement' : 'Retirement Calculator' }}</v-tab>
        <v-tab value="stock_vesting">{{ isMobile ? 'Vesting' : 'Stock Vesting Schedule' }}</v-tab>
        <v-tab value="annual_financial_statements">{{ isMobile ? 'Statements' : 'Annual Financial Statements' }}</v-tab>
      </v-tabs>
    </v-col>
  </v-row>
  <v-container fluid>
    <v-window v-model="tab" :touch="false" class="pa-0">
      <v-window-item value="net_worth">
        <v-row>
          <v-col cols="12">
            <v-card elevation="16">
              <v-card-title class="d-flex align-center">
                <span>Net Worth for {{ selectedYear }}</span>
                <v-spacer></v-spacer>
                <v-tooltip text="Edit chart presets" location="top">
                  <template v-slot:activator="{ props }">
                    <v-btn
                      v-bind="props"
                      icon="mdi-pencil"
                      size="small"
                      variant="text"
                      @click="openPresetDialog(netWorthPresetKeys, 'Edit Net Worth Chart Defaults')"
                    ></v-btn>
                  </template>
                </v-tooltip>
              </v-card-title>
              <v-card-text>
                <v-row>
                  <v-col cols="12" sm="6" md="3">
                    <v-select
                      label="Select Year"
                      v-model="selectedYear"
                      :items="years"
                    ></v-select>
                  </v-col>
                </v-row>
                <p v-if="netWorthLoading">Loading data...</p>
                <p v-else-if="!hasData">
                  No data available for {{ selectedYear }}
                </p>
                <stacked-bar-chart
                  v-else
                  ref="stackedChart"
                  :key="chartKey"
                  :data="netWorth"
                  category-field="month"
                  :stackedFields="['savings', 'investments']"
                  :stackedNames="['Savings', 'Investments']"
                  :height="chartHeight"
                  :stackedColors="stackedColors"
                  breakdown-field="accounts"
                  legend-text-color="#FFFFFF"
                />
              </v-card-text>
            </v-card>
          </v-col>
        </v-row>
        <v-row>
          <v-col cols="6" sm="6" md="4" xl="2">
            <v-text-field
              label="Amount"
              v-model="amount"
              type="number"
              inputmode="decimal"
              prefix="$"
            />
          </v-col>
          <v-col cols="6" sm="6" md="4" xl="2">
            <v-autocomplete label="Type" v-model="type" :items="types">
            </v-autocomplete>
          </v-col>
          <v-col cols="4" sm="4" md="4" xl="2">
            <v-autocomplete label="Month" v-model="month" :items="monthItems">
            </v-autocomplete>
          </v-col>
          <v-col cols="4" sm="4" md="4" xl="2">
            <v-autocomplete label="Year" v-model="year" :items="years">
            </v-autocomplete>
          </v-col>
          <v-col cols="4" sm="4" md="4" xl="2">
            <!-- Searchable, prefilled with previously used names, but free
                 text is accepted so a new account can be added inline. -->
            <v-combobox
              label="Account"
              v-model="account"
              :items="accountOptions"
              :loading="accountsLoading"
              clearable
              hide-selected
              hint="Leave blank for Unidentified"
            ></v-combobox>
          </v-col>
          <v-col cols="12" sm="12" md="4" xl="2" class="d-flex align-center">
            <v-btn
              block
              size="large"
              rounded="lg"
              color="primary"
              :loading="netWorthLoading"
              :disabled="!isAddValid || netWorthLoading"
              @click="addNetWorth()"
              >Add to Net Worth
            </v-btn>
          </v-col>
        </v-row>
        <v-row>
          <v-col cols="12">
            <v-card>
              <v-card-title>
                Net Worth Forecast
                <span class="text-caption ml-2" style="opacity: 0.7">
                  Rolling 12 months + 3-month projection
                </span>
              </v-card-title>
              <v-card-text>
                <p v-if="forecastLoading">Loading forecast...</p>
                <p v-else-if="!forecastHistory.length">
                  No net worth data available to forecast.
                </p>
                <template v-else>
                  <v-alert
                    v-if="!forecastAvailable"
                    type="info"
                    variant="tonal"
                    density="compact"
                    class="mb-3"
                  >
                    {{ forecastReason }}
                  </v-alert>
                  <net-worth-forecast-chart
                    :history="forecastHistory"
                    :forecast="forecastPoints"
                    :stackedColors="stackedColors"
                    :height="chartHeight"
                    legend-text-color="#FFFFFF"
                  />
                </template>
              </v-card-text>
            </v-card>
          </v-col>
        </v-row>
      </v-window-item>
      <v-window-item value="net_worth_prediction">
        <net-worth-prediction :parent-net-worth-data="netWorthData">
        </net-worth-prediction>
      </v-window-item>
      <v-window-item value="retirement_calculator">
        <retirement-calculator :parent-net-worth-data="netWorthData">
        </retirement-calculator>
      </v-window-item>
      <v-window-item value="stock_vesting">
        <stock-vesting> </stock-vesting>
      </v-window-item>
      <v-window-item value="annual_financial_statements">
        <annual-financial-statements> </annual-financial-statements>
      </v-window-item>
    </v-window>
    <v-snackbar
      v-model="snackbar.show"
      :color="snackbar.color"
      :timeout="snackbar.timeout"
      bottom
      right
    >
      {{ snackbar.text }}
      <template v-slot:action="{ attrs }">
        <v-btn text v-bind="attrs" @click="snackbar.show = false">
          Close
        </v-btn>
      </template>
    </v-snackbar>

    <PresetEditDialog
      v-model="presetDialog"
      :preset-keys="presetDialogKeys"
      :title="presetDialogTitle"
      @saved="onPresetsSaved"
    />
  </v-container>
</template>

<script>
import ApiRequests from "@/api/requests";
import StackedBarChart from "@/components/BaseStackedBarChart.vue";
import NetWorthForecastChart from "@/components/NetWorthForecastChart.vue";
import NetWorthPrediction from "@/components/NetWorthPrediction.vue";
import StockVesting from "@/components/StockVesting.vue";
import RetirementCalculator from "@/components/RetirementCalculator.vue";
import AnnualFinancialStatements from "@/components/AnnualFinancialStatements.vue";
import PresetEditDialog from "@/components/PresetEditDialog.vue";
import { useBreakpoints } from "@/composables/useBreakpoints";

export default {
  name: "NetWorth",
  components: {
    NetWorthForecastChart,
    StackedBarChart,
    NetWorthPrediction,
    StockVesting,
    RetirementCalculator,
    AnnualFinancialStatements,
    PresetEditDialog,
  },
  setup() {
    const { isMobile, isDesktop } = useBreakpoints();
    const chartHeight = useBreakpoints().chartHeight(500, 340);

    return {
      isMobile,
      isDesktop,
      chartHeight,
    };
  },
  data() {
    return {
      amount: null,
      netWorthData: {},
      netWorthLoading: true,
      month: null,
      months: [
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
      ],
      selectedYear: new Date().getFullYear().toString(),
      tab: "net_worth",
      type: null,
      types: ["Savings", "Investments"],
      year: new Date().getFullYear().toString(),
      years: [],
      yearRangeStart: 2025,
      stackedColors: ['#74b9ff', '#55efc4'],
      chartKey: 0,
      account: null,
      accountOptions: [],
      accountsLoading: false,
      forecastHistory: [],
      forecastPoints: [],
      forecastAvailable: false,
      forecastReason: "",
      forecastLoading: true,
      snackbar: {
        show: false,
        text: "",
        color: "success",
        timeout: 3000,
      },

      // PresetEditDialog state
      presetDialog: false,
      presetDialogKeys: [],
      presetDialogTitle: "",
    };
  },

  computed: {
    // Three letters on a phone, where the month shares a row with two fields.
    monthItems() {
      return this.months.map((m) => ({ title: this.isMobile ? m.slice(0, 3) : m, value: m }));
    },
    netWorthPresetKeys() {
      return ['general.yearRangeStart', 'colors.netWorthStacked'];
    },
    netWorth() {
      if (!this.netWorthData || !this.netWorthData[this.selectedYear]) {
        return [];
      }

      const yearData = this.netWorthData[this.selectedYear];
      if (!Array.isArray(yearData)) {
        console.error("Net worth data is not an array:", yearData);
        return [];
      }

      return yearData.map((item) => {
        if (!item || typeof item !== "object") {
          return { month: "", savings: 0, investments: 0, accounts: [] };
        }

        return {
          month: item.month || "",
          savings: Number(item.savings || 0),
          investments: Number(item.investments || 0),
          // Per-account rows behind this month, for the tooltip breakdown.
          accounts: Array.isArray(item.accounts) ? item.accounts : [],
        };
      });
    },

    hasData() {
      return Array.isArray(this.netWorth) && this.netWorth.length > 0;
    },

    isAddValid() {
      return (
        this.amount !== null &&
        this.amount !== "" &&
        Number(this.amount) > 0 &&
        !!this.type &&
        !!this.month &&
        !!this.year
      );
    },
  },

  async created() {
    await this.loadPresets();
    this.initializeYears();
  },

  async mounted() {
    this.month = this.months[new Date().getMonth()];
    try {
      await this.getNetWorth();
    } catch (error) {
      console.error("Error in mounted:", error);
    } finally {
      this.netWorthLoading = false;
    }
    await this.getNetWorthForecast();
    await this.getNetWorthAccounts();
  },

  methods: {
    async getNetWorthAccounts() {
      this.accountsLoading = true;
      try {
        const response = await ApiRequests.getNetWorthAccounts();
        const list = response.data?.accounts;
        this.accountOptions = Array.isArray(list) ? list : [];
      } catch (error) {
        // The field still accepts free text without suggestions.
        console.error("Error fetching net worth accounts:", error);
        this.accountOptions = [];
      } finally {
        this.accountsLoading = false;
      }
    },

    async getNetWorthForecast() {
      this.forecastLoading = true;
      try {
        const response = await ApiRequests.getNetWorthForecast();
        const d = response.data || {};
        this.forecastHistory = Array.isArray(d.history) ? d.history : [];
        this.forecastPoints = Array.isArray(d.forecast) ? d.forecast : [];
        this.forecastAvailable = Boolean(d.forecast_available);
        this.forecastReason = d.reason || "";
      } catch (error) {
        console.error("Error fetching net worth forecast:", error);
        this.forecastHistory = [];
        this.forecastPoints = [];
        this.forecastAvailable = false;
      } finally {
        this.forecastLoading = false;
      }
    },

    async loadPresets() {
      try {
        const response = await ApiRequests.getSettings();
        const v = response.data?.values || {};
        if (v['general.yearRangeStart'] != null) this.yearRangeStart = v['general.yearRangeStart'];
        if (Array.isArray(v['colors.netWorthStacked']) && v['colors.netWorthStacked'].length) {
          this.stackedColors = v['colors.netWorthStacked'];
        }
      } catch (error) {
        console.error("Failed to load presets:", error);
      }
    },
    initializeYears() {
      const currentYear = new Date().getFullYear();
      this.years = [];
      // Include years from yearRangeStart to current year
      for (let y = currentYear; y >= this.yearRangeStart; y--) {
        this.years.push(y.toString());
      }
    },

    openPresetDialog(keys, title) {
      this.presetDialogKeys = keys;
      this.presetDialogTitle = title;
      this.presetDialog = true;
    },

    // Apply saved presets in place: rebuild the year list and force the
    // stacked chart to redraw with the new colors.
    onPresetsSaved(updated) {
      if (updated['general.yearRangeStart'] != null) {
        this.yearRangeStart = updated['general.yearRangeStart'];
        this.initializeYears();
      }
      if (Array.isArray(updated['colors.netWorthStacked']) && updated['colors.netWorthStacked'].length) {
        this.stackedColors = updated['colors.netWorthStacked'];
        this.chartKey += 1;
      }
    },

    ensureCurrentYearInList() {
      const currentYear = new Date().getFullYear().toString();
      if (!this.years.includes(currentYear)) {
        this.years.push(currentYear);
        this.years.sort((a, b) => b - a);
      }
    },

    async getNetWorth() {
      this.netWorthLoading = true;
      try {
        const response = await ApiRequests.getNetWorth();
        if (!response || !response.data) {
          console.error("Invalid net worth data response:", response);
          this.showNotification("Failed to load net worth data. Please try again.", "error");
          return this.netWorthData;
        }
        this.netWorthData = response.data;

        // Merge years from API with existing years
        const apiYears = Object.keys(this.netWorthData);
        apiYears.forEach((year) => {
          if (!this.years.includes(year)) {
            this.years.push(year);
          }
        });
        this.years.sort((a, b) => b - a);
        this.ensureCurrentYearInList();

        return this.netWorthData;
      } catch (e) {
        console.error("Failed to get net worth data:", e);
        // Preserve any previously loaded data rather than blanking the chart.
        this.showNotification("Failed to load net worth data. Please try again.", "error");
        return this.netWorthData;
      } finally {
        this.netWorthLoading = false;
      }
    },

    async addNetWorth() {
      if (!this.isAddValid) return;

      this.netWorthLoading = true;

      const typeKey = this.type.toLowerCase();

      // v-combobox yields a string for free text and null when cleared;
      // an empty account is left off so the API applies 'Unidentified'.
      const accountName =
        typeof this.account === "string" ? this.account.trim() : "";

      var data = {
        year: this.year,
        month: this.month,
        type: typeKey,
        amount: this.amount,
        account: accountName,
      };
      try {
        const response = await ApiRequests.addNetWorth(data);
        if (!response || !response.data) {
          console.error("Invalid net worth data response:", response);
          this.showNotification("Failed to add net worth entry. Please try again.", "error");
          return this.netWorthData;
        }
        this.netWorthData = response.data;

        // Merge years from API with existing years
        const apiYears = Object.keys(this.netWorthData);
        apiYears.forEach((year) => {
          if (!this.years.includes(year)) {
            this.years.push(year);
          }
        });
        this.years.sort((a, b) => b - a);
        this.ensureCurrentYearInList();

        this.chartKey++;
        this.amount = null;

        // New data shifts the rolling window and the fit; refresh the forecast.
        this.getNetWorthForecast();
        this.getNetWorthAccounts();

        this.showNotification("Net worth updated");

        return this.netWorthData;
      } catch (e) {
        console.error("Failed to add net worth data:", e);
        // Keep the existing chart data; only surface the error to the user.
        this.showNotification("Failed to add net worth entry. Please try again.", "error");
        return this.netWorthData;
      } finally {
        this.netWorthLoading = false;
      }
    },

    showNotification(text, color = "success") {
      this.snackbar.text = text;
      this.snackbar.color = color;
      this.snackbar.show = true;
    },
  },

  watch: {
    selectedYear() {
      this.chartKey++;

      this.$nextTick(() => {
        if (this.$refs.stackedChart && this.$refs.stackedChart.$refs.chart) {
          this.$refs.stackedChart.$refs.chart.resize();
        }
      });
    },
  },
};
</script>

<style scoped>
.v-container {
  margin-top: 0px;
}
</style>
