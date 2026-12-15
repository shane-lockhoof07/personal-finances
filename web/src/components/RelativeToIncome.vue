<template>
  <v-container fluid>
    <v-card elevation="16">
      <v-card-title class="d-flex align-center">
        <span>
          Past {{ monthsCount }} Months Financial Overview, Net Average
          {{ formatCurrency(netSavings) }}
          <span v-if="monthsCounted" class="text-caption ml-2"
            >({{ monthsCounted }} months)</span
          >
        </span>
        <v-spacer></v-spacer>
        <v-tooltip text="Edit investment amounts" location="top">
          <template v-slot:activator="{ props }">
            <v-btn
              v-bind="props"
              icon="mdi-chart-line-variant"
              size="small"
              variant="text"
              @click="investmentDialog = true"
            ></v-btn>
          </template>
        </v-tooltip>
        <v-tooltip text="Edit overview presets" location="top">
          <template v-slot:activator="{ props }">
            <v-btn
              v-bind="props"
              icon="mdi-pencil"
              size="small"
              variant="text"
              @click="openPresetDialog(overviewPresetKeys, 'Edit Financial Overview Defaults')"
            ></v-btn>
          </template>
        </v-tooltip>
      </v-card-title>
      <v-card-text>
        <stacked-bar-chart
          ref="stackedChart"
          :data="chartData"
          category-field="month"
          :stacked-fields="[
            'investments',
            'rent',
            'spending',
            'moneyTransfers',
          ]"
          :income-fields="['disposableIncome', 'extraIncome']"
          :stacked-names="[
            'Investments',
            'Rent',
            'Spending',
            'Money Transfers',
          ]"
          :income-names="['Disposable Income', 'Extra Income']"
          :height="chartHeight"
          :stacked-colors="['#74b9ff', '#55efc4', '#ff7675']"
          :income-colors="['#a29bfe', '#FFD700']"
          :income-cutoff="incomeCutoff"
          legend-text-color="#FFFFFF"
        />
      </v-card-text>
    </v-card>

    <PresetEditDialog
      v-model="presetDialog"
      :preset-keys="presetDialogKeys"
      :title="presetDialogTitle"
      @saved="onPresetsSaved"
    />

    <InvestmentHistoryDialog
      v-model="investmentDialog"
      @saved="getSpendingPast12Months"
    />
  </v-container>
</template>

<script>
import ApiRequests from "@/api/requests";
import StackedBarChart from "./IncomeStackedBarChart.vue";
import PresetEditDialog from "@/components/PresetEditDialog.vue";
import InvestmentHistoryDialog from "@/components/InvestmentHistoryDialog.vue";

import { useBreakpoints } from "@/composables/useBreakpoints";

export default {

  setup() {

    return { chartHeight: useBreakpoints().chartHeight(500, 340) };

  },
  name: "FinancialOverview",
  components: {
    StackedBarChart,
    PresetEditDialog,
    InvestmentHistoryDialog,
  },
  data() {
    return {
      netSavings: 0,
      monthsCounted: 0,
      monthsCount: 12,
      incomeCutoff: 5000,
      presetDialog: false,
      presetDialogKeys: [],
      presetDialogTitle: "",
      investmentDialog: false,
      detailDialog: false,
      selectedMonth: "",
      selectedCategory: "",
      selectedValue: 0,
      selectedData: null,
      updatedValue: null,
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
      financialData: [],
    };
  },

  computed: {
    overviewPresetKeys() {
      return ['spending.past12MonthsCount', 'spending.incomeCutoff'];
    },
    chartData() {
      if (!this.financialData || this.financialData.length === 0) {
        return [];
      }
      return this.financialData;
    },
  },

  async mounted() {
    await this.loadPresets();
    if (this.financialData.length < 1) {
      this.getSpendingPast12Months();
    }
  },

  methods: {
    async loadPresets() {
      try {
        const response = await ApiRequests.getSettings();
        const v = response.data?.values || {};
        if (v['spending.past12MonthsCount'] != null) this.monthsCount = v['spending.past12MonthsCount'];
        if (v['spending.incomeCutoff'] != null) this.incomeCutoff = v['spending.incomeCutoff'];
      } catch (e) {
        console.error("Failed to load overview presets:", e);
      }
    },

    openPresetDialog(keys, title) {
      this.presetDialogKeys = keys;
      this.presetDialogTitle = title;
      this.presetDialog = true;
    },

    // The month count and cutoff are computed server-side, so re-fetch the
    // data (and update the title/tooltip) after saving.
    async onPresetsSaved(updated) {
      if (updated['spending.past12MonthsCount'] != null) this.monthsCount = updated['spending.past12MonthsCount'];
      if (updated['spending.incomeCutoff'] != null) this.incomeCutoff = updated['spending.incomeCutoff'];
      await this.getSpendingPast12Months();
    },

    async getSpendingPast12Months() {
      try {
        const response = await ApiRequests.getSpendingPast12Months();
        this.financialData = response.data.data;
        this.netSavings = response.data.avg;
        this.monthsCounted = response.data.months_counted;
      } catch (e) {
        console.log("failed", e);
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
  },
};
</script>
