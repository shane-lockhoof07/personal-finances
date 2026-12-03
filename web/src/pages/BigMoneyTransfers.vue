<template>
  <v-layout>
    <v-row no-gutters align="center">
      <v-col
        :cols="tab !== 'moneyTransfers' ? 11 : 12"
        :sm="tab !== 'moneyTransfers' ? 11 : 12"
        :md="tab !== 'moneyTransfers' ? 11 : 12"
      >
        <v-tabs v-model="tab" bg-color="#ccccccff" height="56">
          <v-tab value="income">Income</v-tab>
          <v-tab value="rent">Rent</v-tab>
          <v-tab value="moneyTransfers">Money Transfers</v-tab>
          <v-spacer></v-spacer>
          <v-tooltip text="Edit year-range preset" location="top">
            <template v-slot:activator="{ props }">
              <v-btn
                v-bind="props"
                icon="mdi-pencil"
                variant="text"
                class="align-self-center mr-2"
                @click="openPresetDialog(['general.yearRangeStart'], 'Edit Year Range Default')"
              ></v-btn>
            </template>
          </v-tooltip>
        </v-tabs>
      </v-col>
      <v-col
        v-if="tab !== 'moneyTransfers'"
        cols="1"
        sm="1"
        md="1"
        class="d-flex align-center px-0"
      >
        <v-autocomplete
          v-model="year"
          :items="years"
          density="compact"
          variant="plain"
          bg-color="#ccccccff"
          hide-details
          :disabled="bigMoneyLoading"
          class="year-selector ma-0 pa-0"
        >
        </v-autocomplete>
      </v-col>
    </v-row>
  </v-layout>

  <v-progress-linear
    :active="bigMoneyLoading"
    :indeterminate="bigMoneyLoading"
    color="#FFFFFF"
  ></v-progress-linear>
  <v-window v-model="tab">
    <v-window-item value="income">
      <v-container fluid>
        <v-row>
          <v-col cols="12">
            <v-card elevation="16">
              <v-card-title> Add New Income Entry </v-card-title>
              <v-card-text>
                <v-form
                  ref="incomeForm"
                  @submit.prevent="addIncome"
                  :disabled="bigMoneyLoading"
                >
                  <v-row align="center">
                    <v-col cols="12" sm="12" md="4">
                      <v-text-field
                        label="Income Amount"
                        v-model="newIncome"
                        type="number"
                        prefix="$"
                        variant="outlined"
                        :rules="[
                          (v) => !!v || 'Income is required',
                          (v) => v > 0 || 'Income must be positive',
                        ]"
                        density="comfortable"
                        :disabled="bigMoneyLoading"
                      >
                      </v-text-field>
                    </v-col>
                    <v-col cols="12" sm="12" md="4">
                      <v-autocomplete
                        label="Month"
                        v-model="newMonth"
                        :items="months"
                        variant="outlined"
                        :rules="[(v) => !!v || 'Month is required']"
                        density="comfortable"
                        :disabled="bigMoneyLoading"
                      >
                      </v-autocomplete>
                    </v-col>
                    <v-col cols="12" sm="12" md="4">
                      <v-btn
                        block
                        size="x-large"
                        rounded="lg"
                        color="primary"
                        type="submit"
                        :loading="bigMoneyLoading"
                        :disabled="!isFormValid || bigMoneyLoading"
                      >
                        Add Income
                      </v-btn>
                    </v-col>
                  </v-row>
                </v-form>
              </v-card-text>
            </v-card>
          </v-col>
        </v-row>
        <v-row>
          <v-col cols="12">
            <v-card elevation="16">
              <v-card-title> After Tax Income for {{ year }} </v-card-title>
              <v-card-text>
                <v-row>
                  <reactive-bar-chart
                    ref="barChart"
                    :key="'income-chart-' + year + '-' + chartUpdateTrigger"
                    :data="incomeData"
                    category-field="month"
                    :value-fields="['value']"
                    :series-names="['Income']"
                    :colors="['#4CAF50']"
                    :height="chartHeight"
                    :loading="bigMoneyLoading"
                    legend-text-color="#FFFFFF"
                    sort-field="monthIndex"
                    :enable-zoom="false"
                    @bar-click="handleBarClick"
                  >
                    <template v-slot:empty>
                      <v-alert
                        type="info"
                        text="No income data available for this year"
                        class="ma-4"
                      ></v-alert>
                    </template>
                  </reactive-bar-chart>
                </v-row>
                <v-row align="center">
                  <v-col cols="12" sm="3" md="3" align="center">
                    <div class="text-subtitle-1">Total Annual Income</div>
                    <div class="text-h5">{{ formatCurrency(totalIncome) }}</div>
                  </v-col>
                  <v-col cols="12" sm="3" md="3" align="center">
                    <div class="text-subtitle-1">Monthly Average</div>
                    <div class="text-h5">
                      {{ formatCurrency(averageIncome) }}
                    </div>
                  </v-col>
                  <v-col cols="12" sm="3" md="3" align="center">
                    <div class="text-subtitle-1">Highest Month</div>
                    <div class="text-h5">{{ highestMonth }}</div>
                    <div class="text-subtitle-2">
                      {{ formatCurrency(highestIncome) }}
                    </div>
                  </v-col>
                  <v-col cols="12" sm="3" md="3" align="center">
                    <div class="text-subtitle-1">Lowest Month</div>
                    <div class="text-h5">{{ lowestMonth }}</div>
                    <div class="text-subtitle-2">
                      {{ formatCurrency(lowestIncome) }}
                    </div>
                  </v-col>
                </v-row>
              </v-card-text>
            </v-card>
          </v-col>
        </v-row>
        <v-row>
          <v-col cols="12">
            <v-card elevation="16">
              <v-card-title class="d-flex align-center">
                Income — Rolling {{ incomeRollingMonths }} Months
                <v-spacer></v-spacer>
                <v-tooltip text="Edit rolling-months preset" location="top">
                  <template v-slot:activator="{ props }">
                    <v-btn
                      v-bind="props"
                      icon="mdi-pencil"
                      variant="text"
                      density="comfortable"
                      @click="openPresetDialog(['income.rollingMonths'], 'Edit Rolling Months Default')"
                    ></v-btn>
                  </template>
                </v-tooltip>
              </v-card-title>
              <v-card-text>
                <v-row>
                  <reactive-bar-chart
                    :key="'income-rolling-' + incomeRollingMonths + '-' + chartUpdateTrigger"
                    :data="rollingIncomeData"
                    category-field="label"
                    :value-fields="['value']"
                    :series-names="['Income']"
                    :colors="['#4CAF50']"
                    :height="chartHeight"
                    :loading="bigMoneyLoading"
                    legend-text-color="#FFFFFF"
                    sort-field="orderIndex"
                    :enable-zoom="false"
                  >
                    <template v-slot:empty>
                      <v-alert
                        type="info"
                        text="No income data available"
                        class="ma-4"
                      ></v-alert>
                    </template>
                  </reactive-bar-chart>
                </v-row>
              </v-card-text>
            </v-card>
          </v-col>
        </v-row>
        <v-row>
          <v-col cols="12">
            <v-card elevation="16">
              <v-card-title class="d-flex align-center">
                Income by Year
                <v-spacer></v-spacer>
                <v-tooltip text="Edit by-year start preset" location="top">
                  <template v-slot:activator="{ props }">
                    <v-btn
                      v-bind="props"
                      icon="mdi-pencil"
                      variant="text"
                      density="comfortable"
                      @click="openPresetDialog(['income.byYearStart'], 'Edit Income By-Year Start')"
                    ></v-btn>
                  </template>
                </v-tooltip>
              </v-card-title>
              <v-card-text>
                <v-row>
                  <reactive-bar-chart
                    :key="'income-by-year-' + incomeByYearStart + '-' + chartUpdateTrigger"
                    :data="incomeByYearData"
                    category-field="label"
                    :value-fields="['value']"
                    :series-names="['Income']"
                    :colors="['#4CAF50']"
                    :height="chartHeight"
                    :loading="bigMoneyLoading"
                    legend-text-color="#FFFFFF"
                    sort-field="orderIndex"
                    :enable-zoom="false"
                  >
                    <template v-slot:empty>
                      <v-alert
                        type="info"
                        text="No income data available"
                        class="ma-4"
                      ></v-alert>
                    </template>
                  </reactive-bar-chart>
                </v-row>
              </v-card-text>
            </v-card>
          </v-col>
        </v-row>
      </v-container>
    </v-window-item>
    <v-window-item value="rent">
      <rent :rent="rent" :year="year" :years="years"></rent>
    </v-window-item>
    <v-window-item value="moneyTransfers">
      <money-transfers
        :selected-month="moneyTransfersMonth"
        :selected-year="moneyTransfersYear"
        :months="months"
        :years="years"
        @update:selected-month="moneyTransfersMonth = $event"
        @update:selected-year="moneyTransfersYear = $event"
      ></money-transfers>
    </v-window-item>
  </v-window>

  <!-- Update Income Dialog -->
  <v-dialog
    v-model="updateDialog"
    :max-width="isMobile ? '100%' : '500px'"
    :fullscreen="isMobile"
  >
    <v-card elevation="16">
      <v-card-title>
        Update Income for {{ selectedMonth }} {{ year }}
      </v-card-title>
      <v-card-text>
        <v-text-field
          label="Income Amount"
          v-model="updatedIncome"
          type="number"
          prefix="$"
          variant="outlined"
          :rules="[
            (v) => v !== null || 'Income is required',
            (v) => v >= 0 || 'Income cannot be negative',
          ]"
          density="comfortable"
          :disabled="bigMoneyLoading"
        ></v-text-field>
      </v-card-text>
      <v-card-actions>
        <v-spacer></v-spacer>
        <v-btn variant="text" @click="updateDialog = false">Cancel</v-btn>
        <v-btn
          color="primary"
          variant="text"
          @click="updateIncome"
          :disabled="!isUpdateFormValid || bigMoneyLoading"
        >
          Save
        </v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>

  <!-- Snackbar for errors -->
  <v-snackbar v-model="snackbar" :color="snackbarColor" :timeout="3000">
    {{ snackbarText }}
  </v-snackbar>

  <PresetEditDialog
    v-model="presetDialog"
    :preset-keys="presetDialogKeys"
    :title="presetDialogTitle"
    @saved="onPresetsSaved"
  />
</template>

<script>
import { computed } from 'vue';
import ApiRequests from "@/api/requests";
import ReactiveBarChart from "@/components/ReactiveBarChart.vue";
import Rent from "@/components/Rent.vue";
import MoneyTransfers from "@/components/MoneyTransfers.vue";
import PresetEditDialog from "@/components/PresetEditDialog.vue";
import { useBreakpoints } from "@/composables/useBreakpoints";
import { rollingByMonth, sumByYear } from "@/composables/transferAggregations";

export default {
  name: "BigMoneyTransfers",
  components: {
    ReactiveBarChart,
    Rent,
    MoneyTransfers,
    PresetEditDialog,
  },
  setup() {
    const { isMobile, isDesktop } = useBreakpoints();
    const chartHeight = computed(() => isMobile.value ? '350px' : '460px');

    return {
      isMobile,
      isDesktop,
      chartHeight,
    };
  },
  data() {
    return {
      bigMoneyLoading: false,
      chartUpdateTrigger: 0,
      income: {},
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
      newIncome: null,
      newMonth: null,
      rent: {},
      selectedMonth: "",
      selectedValue: 0,
      selectedBarData: null,
      snackbar: false,
      snackbarColor: "error",
      snackbarText: "",
      tab: "income",
      updateDialog: false,
      updatedIncome: null,
      year: new Date().getFullYear().toString(),
      years: [],
      yearRangeStart: 2025,
      incomeRollingMonths: 12,
      incomeByYearStart: 2025,
      presetDialog: false,
      presetDialogKeys: [],
      presetDialogTitle: "",
      // Money Transfers dropdown state
      moneyTransfersMonth: null,
      moneyTransfersYear: new Date().getFullYear().toString(),
    };
  },

  computed: {
    incomeData() {
      if (!this.income || !this.income[this.year]) {
        return [];
      }

      const yearData = this.income[this.year];

      const result = this.months.map((month, index) => {
        const value =
          yearData[month] !== undefined ? Number(yearData[month]) : 0;

        return {
          month,
          monthIndex: index,
          value: value,
        };
      });

      return result;
    },

    rollingIncomeData() {
      return rollingByMonth(this.income, this.months, this.incomeRollingMonths);
    },

    incomeByYearData() {
      return sumByYear(this.income, this.months, this.incomeByYearStart);
    },

    hasIncomeData() {
      return this.incomeData.some((item) => item.value > 0);
    },

    totalIncome() {
      return this.incomeData.reduce((sum, item) => sum + item.value, 0);
    },

    averageIncome() {
      const nonZeroMonths = this.incomeData.filter((item) => item.value > 0);
      if (nonZeroMonths.length === 0) return 0;
      return this.totalIncome / nonZeroMonths.length;
    },

    highestIncome() {
      if (!this.hasIncomeData) return 0;
      return Math.max(...this.incomeData.map((item) => item.value));
    },

    highestMonth() {
      if (!this.hasIncomeData) return "None";
      const highestItem = this.incomeData.find(
        (item) => item.value === this.highestIncome
      );
      return highestItem ? highestItem.month : "None";
    },

    lowestIncome() {
      if (!this.hasIncomeData) return 0;
      const nonZeroIncomes = this.incomeData.filter((item) => item.value > 0);
      if (nonZeroIncomes.length === 0) return 0;
      return Math.min(...nonZeroIncomes.map((item) => item.value));
    },

    lowestMonth() {
      if (!this.hasIncomeData) return "None";
      const nonZeroIncomes = this.incomeData.filter((item) => item.value > 0);
      if (nonZeroIncomes.length === 0) return "None";
      const lowestItem = nonZeroIncomes.find(
        (item) => item.value === this.lowestIncome
      );
      return lowestItem ? lowestItem.month : "None";
    },

    isFormValid() {
      return this.newIncome > 0 && this.newMonth;
    },

    isUpdateFormValid() {
      return this.updatedIncome !== null && this.updatedIncome >= 0;
    },
  },

  watch: {
    year(newValue) {
      this.chartUpdateTrigger += 1;
      this.updateNextAvailableMonth();
    },
  },

  async created() {
    const currentDate = new Date();
    this.newMonth = this.months[currentDate.getMonth()];
    this.year = currentDate.getFullYear().toString();
    this.moneyTransfersMonth = this.months[currentDate.getMonth()];
    await this.loadPresets();
    this.initializeYears();
  },

  mounted() {
    if (!this.income || Object.keys(this.income).length === 0) {
      this.bigMoneyLoading = true;
      this.getIncome();
    }

    if (!this.rent || Object.keys(this.rent).length === 0) {
      this.bigMoneyLoading = true;
      this.getRent();
    }
  },

  methods: {
    async loadPresets() {
      try {
        const response = await ApiRequests.getSettings();
        const values = response.data?.values || {};
        if (values['general.yearRangeStart'] != null)
          this.yearRangeStart = values['general.yearRangeStart'];
        if (values['income.rollingMonths'] != null)
          this.incomeRollingMonths = values['income.rollingMonths'];
        if (values['income.byYearStart'] != null)
          this.incomeByYearStart = values['income.byYearStart'];
      } catch (error) {
        console.error("Failed to load presets:", error);
      }
    },
    initializeYears() {
      const currentYear = new Date().getFullYear();
      this.years = [];
      // Include years from yearRangeStart to current year
      for (let y = this.yearRangeStart; y <= currentYear; y++) {
        this.years.push(y.toString());
      }
      // Ensure current year is selected
      if (!this.years.includes(this.year)) {
        this.years.push(this.year);
        this.years.sort((a, b) => b - a);
      }
    },

    openPresetDialog(keys, title) {
      this.presetDialogKeys = keys;
      this.presetDialogTitle = title;
      this.presetDialog = true;
    },

    onPresetsSaved(updated) {
      if (updated['general.yearRangeStart'] != null) {
        this.yearRangeStart = updated['general.yearRangeStart'];
        this.initializeYears();
      }
      if (updated['income.rollingMonths'] != null) {
        this.incomeRollingMonths = updated['income.rollingMonths'];
      }
      if (updated['income.byYearStart'] != null) {
        this.incomeByYearStart = updated['income.byYearStart'];
      }
    },

    ensureCurrentYearInList() {
      const currentYear = new Date().getFullYear().toString();
      if (!this.years.includes(currentYear)) {
        this.years.push(currentYear);
        this.years.sort((a, b) => b - a);
      }
    },

    async getIncome() {
      try {
        const response = await ApiRequests.getIncome();
        this.income = response.data;

        // Merge years from API with existing years
        const apiYears = Object.keys(this.income);
        apiYears.forEach((year) => {
          if (!this.years.includes(year)) {
            this.years.push(year);
          }
        });
        this.years.sort((a, b) => b - a);
        this.ensureCurrentYearInList();

        this.updateNextAvailableMonth();
        this.chartUpdateTrigger += 1;
      } catch (e) {
        console.error("Failed to fetch income data:", e);
        this.showError("Failed to load income data. Please try again.");
      } finally {
        this.bigMoneyLoading = false;
      }
    },

    async getRent() {
      try {
        const response = await ApiRequests.getRent();
        this.rent = response.data;

        // Merge years from API with existing years
        const rentYears = Object.keys(response.data);
        rentYears.forEach((year) => {
          if (!this.years.includes(year)) {
            this.years.push(year);
          }
        });
        this.years.sort((a, b) => b - a);
        this.ensureCurrentYearInList();
      } catch (e) {
        console.error("Failed to fetch rent data:", e);
        this.showError("Failed to load rent data. Please try again.");
      } finally {
        this.bigMoneyLoading = false;
      }
    },

    updateNextAvailableMonth() {
      this.newMonth = this.months[new Date().getMonth()];
    },

    async addIncome() {
      if (!this.isFormValid) return;

      const data = {
        year: this.year,
        month: this.newMonth,
        amount: this.newIncome,
      };

      this.bigMoneyLoading = true;

      try {
        const response = await ApiRequests.addIncome(data);
        this.newIncome = null;
        this.income = response.data;

        // Merge years from API
        const apiYears = Object.keys(this.income);
        apiYears.forEach((year) => {
          if (!this.years.includes(year)) {
            this.years.push(year);
          }
        });
        this.years.sort((a, b) => b - a);
        this.ensureCurrentYearInList();

        this.chartUpdateTrigger += 1;
        // Keep the selected month so several months can be entered in a row;
        // only the amount is cleared (above). resetValidation() clears the
        // validation state without wiping the field values like reset() does.
        this.$refs.incomeForm.resetValidation();
      } catch (e) {
        console.error("Failed to add income:", e);
        this.showError("Failed to add income. Please try again.");
      } finally {
        this.bigMoneyLoading = false;
      }
    },

    async updateIncome() {
      if (!this.isUpdateFormValid) return;

      const data = {
        year: this.year,
        month: this.selectedMonth,
        amount: this.updatedIncome,
      };

      this.bigMoneyLoading = true;

      try {
        const response = await ApiRequests.updateIncome(data);
        this.income = response.data;

        // Merge years from API
        const apiYears = Object.keys(this.income);
        apiYears.forEach((year) => {
          if (!this.years.includes(year)) {
            this.years.push(year);
          }
        });
        this.years.sort((a, b) => b - a);
        this.ensureCurrentYearInList();

        this.updateNextAvailableMonth();

        this.chartUpdateTrigger += 1;
        this.updateDialog = false;
      } catch (e) {
        console.error("Failed to update income:", e);
        this.showError("Failed to update income. Please try again.");
      } finally {
        this.bigMoneyLoading = false;
      }
    },

    handleBarClick(params) {
      if (params && params.name) {
        this.selectedMonth = params.name;
        this.selectedValue = params.value || 0;
        this.updatedIncome = this.selectedValue;
        this.updateDialog = true;
      }
    },

    formatCurrency(value) {
      return new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
        minimumFractionDigits: 0,
        maximumFractionDigits: 0,
      }).format(value);
    },

    showError(message) {
      this.snackbarText = message;
      this.snackbarColor = "error";
      this.snackbar = true;
    },
  },
};
</script>

<style scoped>
.year-selector {
  min-width: 80px;
  height: 56px;
}

.year-selector :deep(.v-field__input) {
  padding-top: 16px;
  padding-bottom: 16px;
  min-height: 56px;
}
</style>
