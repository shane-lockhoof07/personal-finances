<template>
  <v-tabs v-model="tab" bg-color="#ccccccff" height="56">
    <v-tab value="recent_spending">Recent Spending</v-tab>
    <v-tab value="year_to_date">Year to Date</v-tab>
    <v-tab value="relative_to_income">Relative to Income</v-tab>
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
  <v-progress-linear
    :active="spendingLoading"
    :indeterminate="spendingLoading"
    color="#FFFFFF"
  ></v-progress-linear>
  <v-container fluid>
    <v-window v-model="tab">
      <v-window-item value="recent_spending">
        <v-container fluid>
          <v-row justify="center">
            <v-col cols="12">
              <v-card rounded="lg" elevation="16">
                <v-card-title align="center">
                  Spending This Month, Net ${{ remainder }}
                </v-card-title>
                <v-card-text>
                  <bar-chart
                    :data="spendingPast30"
                    category-field="category"
                    :value-fields="['spending', 'budget']"
                    :series-names="['Actual', 'Budget']"
                    :colors="['#ccccccff', '#fd9223ff']"
                    :height="chartHeight"
                    legend-text-color="#FFFFFF"
                    :clickable="true"
                    @bar-click="handleBarClick($event, getCurrentMonth(), getCurrentYear())"
                  />
                </v-card-text>
              </v-card>
            </v-col>
          </v-row>
          <v-row justify="center">
            <v-col cols="12">
              <v-card rounded="lg" elevation="16">
                <v-card-title align="center">
                  Spending Last Month, Net ${{ lastMonthRemainder }}
                </v-card-title>
                <v-card-text>
                  <bar-chart
                    :data="spendingLastMonth"
                    category-field="category"
                    :value-fields="['spending', 'budget']"
                    :series-names="['Actual', 'Budget']"
                    :colors="['#ccccccff', '#fd9223ff']"
                    :height="chartHeight"
                    legend-text-color="#FFFFFF"
                    :clickable="true"
                    @bar-click="handleBarClick($event, getLastMonth(), getLastMonthYear())"
                  />
                </v-card-text>
              </v-card>
            </v-col>
          </v-row>
          <v-row>
            <v-col cols="12" sm="6" md="6">
              <v-autocomplete
                label="Select a Specific Month"
                v-model="selectedMonth"
                :items="months"
                clearable
              >
              </v-autocomplete>
            </v-col>
            <v-col cols="12" sm="6" md="6">
              <v-autocomplete
                label="Select a Specific Year"
                v-model="selectedYear"
                :items="years"
                clearable
              >
              </v-autocomplete>
            </v-col>
          </v-row>
          <v-row v-if="selectedMonth && selectedYear">
            <v-col cols="12">
              <v-card rounded="lg" elevation="16">
                <v-card-title align="center">
                  Spending for {{ selectedMonth }} {{ selectedYear }}, Net ${{
                    specificMonthNet
                  }}
                  <span v-if="specificMonthLoading">
                    <v-progress-circular
                      indeterminate
                      size="24"
                    ></v-progress-circular>
                  </span>
                </v-card-title>
                <v-card-text
                  v-if="specificMonthData && specificMonthData.length > 1"
                >
                  <bar-chart
                    :data="specificMonthData"
                    category-field="category"
                    :value-fields="['spending', 'budget']"
                    :series-names="['Actual', 'Budget']"
                    :colors="['#ccccccff', '#fd9223ff']"
                    :height="chartHeight"
                    legend-text-color="#FFFFFF"
                    :clickable="true"
                    @bar-click="handleBarClick($event, months.indexOf(selectedMonth) + 1, selectedYear)"
                  />
                </v-card-text>
                <v-card-text v-else-if="specificMonthLoading">
                  <p>Loading data...</p>
                </v-card-text>
                <v-card-text v-else>
                  <p>
                    No data available for {{ selectedMonth }},
                    {{ selectedYear }}
                  </p>
                </v-card-text>
              </v-card>
            </v-col>
          </v-row>
        </v-container>
      </v-window-item>
      <v-window-item value="year_to_date">
        <year-to-date-spending> </year-to-date-spending>
      </v-window-item>
      <v-window-item value="relative_to_income">
        <relative-to-income> </relative-to-income>
      </v-window-item>
    </v-window>

    <!-- Transaction Dialog -->
    <v-dialog
      v-model="transactionDialog"
      :max-width="isMobile ? '100%' : '800px'"
      :fullscreen="isMobile"
      scrollable
    >
      <v-card>
        <v-card-title class="text-h5">
          {{ toProperCase(selectedCategory) }}
          <v-spacer></v-spacer>
          <v-btn
            v-if="isMobile"
            icon
            @click="transactionDialog = false"
            size="large"
          >
            <v-icon>mdi-close</v-icon>
          </v-btn>
        </v-card-title>
        <v-card-subtitle>
          Spent: ${{ selectedSpending }}, Budgeted: ${{ selectedBudget }}
        </v-card-subtitle>
        <v-divider></v-divider>
        <v-card-text :style="isMobile ? {} : { 'max-height': '500px' }">
          <v-progress-circular
            v-if="transactionsLoading"
            indeterminate
            color="primary"
          ></v-progress-circular>

          <!-- Mobile: Card-based layout -->
          <div v-else-if="isMobile">
            <v-card
              v-for="(transaction, index) in categoryTransactions"
              :key="transaction.id"
              class="mb-3"
              elevation="2"
            >
              <v-card-text>
                <div class="text-h6 mb-2">{{ transaction.vendor }}</div>
                <div class="text-subtitle-2 mb-2">
                  {{ formatDate(transaction.date) }}
                </div>
                <div class="text-subtitle-2 mb-2">
                  {{ transaction.card_issuer }}
                </div>
                <div
                  class="text-h5"
                  :class="transaction.amount < 0 ? 'text-error' : 'text-primary'"
                >
                  {{ formatAmount(transaction.amount) }}
                </div>
              </v-card-text>
            </v-card>
          </div>

          <!-- Desktop: List layout -->
          <v-list v-else>
            <v-list-item
              v-for="(transaction, index) in categoryTransactions"
              :key="transaction.id"
              :class="{ 'border-bottom': index < categoryTransactions.length - 1 }"
            >
              <v-list-item-content>
                <v-list-item-title>
                  {{ transaction.vendor }}
                </v-list-item-title>
                <v-list-item-subtitle>
                  {{ formatDate(transaction.date) }} - {{ transaction.card_issuer }}
                </v-list-item-subtitle>
              </v-list-item-content>
              <template v-slot:append>
                <div class="text-h6" :class="{ 'text-error': transaction.amount < 0 }">
                  {{ formatAmount(transaction.amount) }}
                </div>
              </template>
            </v-list-item>
          </v-list>
        </v-card-text>
        <v-divider v-if="!isMobile"></v-divider>
        <v-card-actions v-if="!isMobile">
          <v-spacer></v-spacer>
          <v-btn color="primary" text @click="transactionDialog = false">
            Close
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <PresetEditDialog
      v-model="presetDialog"
      :preset-keys="presetDialogKeys"
      :title="presetDialogTitle"
      @saved="onPresetsSaved"
    />
  </v-container>
</template>

<script>
import { computed } from 'vue';
import ApiRequests from "@/api/requests";
import BarChart from "@/components/BarChart.vue";
import YearToDateSpending from "@/components/YearToDateSpending.vue";
import RelativeToIncome from "@/components/RelativeToIncome.vue";
import PresetEditDialog from "@/components/PresetEditDialog.vue";
import { useBreakpoints } from "@/composables/useBreakpoints";

export default {
  name: "SpendingInformation",
  components: {
    BarChart,
    YearToDateSpending,
    RelativeToIncome,
    PresetEditDialog,
  },
  setup() {
    const { isMobile, isDesktop } = useBreakpoints();
    const chartHeight = computed(() => isMobile.value ? '350px' : '500px');

    return {
      isMobile,
      isDesktop,
      chartHeight,
    };
  },
  data() {
    return {
      categories: {},
      categoryTransactions: [],
      currentMonth: new Date().getMonth().toString(),
      lastMonthRemainder: 0,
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
      orderedCategories: [],
      remainder: 0,
      selectedBudget: 0,
      selectedCategory: "",
      selectedMonth: null,
      selectedSpending: 0,
      selectedYear: new Date().getFullYear().toString(),
      specificMonthData: null,
      specificMonthLoading: false,
      specificMonthCache: {},
      specificMonthNet: 0,
      spendingByMonth: [{ month: { category: "", spending: 0, budget: 0 } }],
      spendingLastMonth: [{ category: "", spending: 0, budget: 0 }],
      spendingLoading: false,
      spendingPast30: [{ category: "", spending: 0, budget: 0 }],
      tab: "recent_spending",
      transactionDialog: false,
      transactionsLoading: false,
      years: [],
      yearRangeStart: 2025,
      presetDialog: false,
      presetDialogKeys: [],
      presetDialogTitle: "",
    };
  },

  computed: {},

  watch: {
    selectedMonth() {
      if (this.selectedMonth && this.selectedYear) {
        this.getSpecificMonthData();
      }
    },
    selectedYear() {
      if (this.selectedMonth && this.selectedYear) {
        this.getSpecificMonthData();
      }
    },
  },

  async created() {
    await this.loadPresets();
    this.initializeYears();
  },

  mounted() {
    if (this.orderedCategories.length == 0) {
      this.sortedCategories();
      this.spendingLoading = true;
    }
    if (this.spendingPast30.length == 1) {
      this.getSpendingPast30Categorized();
      this.spendingLoading = true;
    }
    if (this.spendingLastMonth.length == 1) {
      this.getSpendingLastMonthCategorized();
      this.spendingLoading = true;
    }
    if (this.spendingByMonth.length == 1) {
      this.getSpendingByMonth();
      this.spendingLoading = true;
    }
  },

  methods: {
    async loadPresets() {
      try {
        const response = await ApiRequests.getSettings();
        const start = response.data?.values?.['general.yearRangeStart'];
        if (start != null) this.yearRangeStart = start;
      } catch (error) {
        console.error("Failed to load presets:", error);
      }
    },
    initializeYears() {
      const currentYear = new Date().getFullYear();
      this.years = [];
      for (let y = currentYear; y >= this.yearRangeStart; y--) {
        this.years.push(y.toString());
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
    },

    async getCategories() {
      try {
        const response = await ApiRequests.getCategories();
        this.categories = response.data;
        return response.data;
      } catch (e) {
        console.log("failed", e);
      }
      this.spendingLoading = false;
    },

    async sortedCategories() {
      await this.getCategories();
      this.orderedCategories = Array(Object.keys(this.categories).length).fill(
        null
      );
      Object.entries(this.categories).forEach(([category, rank]) => {
        let position = rank - 1;
        this.orderedCategories[position] = category;
      });
      this.spendingLoading = false;
    },

    async getSpendingPast30Categorized() {
      const response = await ApiRequests.getSpendingPast30Categorized();
      const spending = response.data.spending;
      this.remainder = response.data.net;
      this.spendingPast30 = Object.entries(spending).map(
        ([category, amount]) => ({
          category: this.toProperCase(category),
          spending: amount[0],
          budget: amount[1],
        })
      );
      this.spendingLoading = false;
    },

    async getSpendingLastMonthCategorized() {
      const response = await ApiRequests.getSpendingLastMonthCategorized();
      const spending = response.data.spending;
      this.lastMonthRemainder = response.data.net;
      this.spendingLastMonth = Object.entries(spending).map(
        ([category, amount]) => ({
          category: this.toProperCase(category),
          spending: amount[0],
          budget: amount[1],
        })
      );
      this.spendingLoading = false;
    },

    async getSpendingByMonth() {
      const response = await ApiRequests.getSpendingLastMonthCategorized();
      this.spendingLoading = false;
    },

    toProperCase(str) {
      return str
        .split(" ")
        .map(
          (word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase()
        )
        .join(" ");
    },

    async getSpecificMonthData() {
      const cacheKey = `${this.selectedMonth}-${this.selectedYear}`;
      if (this.specificMonthCache[cacheKey]) {
        this.specificMonthData = this.specificMonthCache[cacheKey].data;
        this.specificMonthNet = this.specificMonthCache[cacheKey].net;
        return;
      }

      this.specificMonthLoading = true;
      try {
        const monthNumber = this.months.indexOf(this.selectedMonth) + 1;

        const response = await ApiRequests.getSpendingForSpecificMonth(
          monthNumber,
          this.selectedYear
        );
        const spending = response.data.spending;
        const net = response.data.net;

        if (spending) {
          this.specificMonthData = Object.entries(spending).map(
            ([category, amount]) => ({
              category: this.toProperCase(category),
              spending: amount[0],
              budget: amount[1],
            })
          );

          this.specificMonthNet = net;

          this.specificMonthCache[cacheKey] = {
            data: this.specificMonthData,
            net: this.specificMonthNet,
          };
        } else {
          this.specificMonthData = [];
        }
      } catch (error) {
        console.error("Error fetching specific month data:", error);
        this.specificMonthData = [];
      } finally {
        this.specificMonthLoading = false;
      }
    },

    getCurrentMonth() {
      return new Date().getMonth() + 1;
    },

    getCurrentYear() {
      return new Date().getFullYear().toString();
    },

    getLastMonth() {
      const currentMonth = new Date().getMonth() + 1;
      return currentMonth === 1 ? 12 : currentMonth - 1;
    },

    getLastMonthYear() {
      const currentMonth = new Date().getMonth() + 1;
      const currentYear = new Date().getFullYear();
      return currentMonth === 1 ? (currentYear - 1).toString() : currentYear.toString();
    },

    async handleBarClick(event, month, year) {
      this.selectedCategory = event.category.toLowerCase();
      this.selectedSpending = Math.round(event.spending);
      this.selectedBudget = Math.round(event.budget);

      this.transactionDialog = true;
      this.transactionsLoading = true;

      try {
        const response = await ApiRequests.getTransactionsByCategory(
          this.selectedCategory,
          month,
          year
        );
        this.categoryTransactions = response.data.transactions;
      } catch (error) {
        console.error("Error fetching transactions:", error);
        this.categoryTransactions = [];
      } finally {
        this.transactionsLoading = false;
      }
    },

    // Transactions are stored with expenses positive and refunds/credits
    // negative. Keep the sign visible: Math.abs() here would render a refund
    // identically to a charge of the same size.
    formatAmount(amount) {
      const value = Number(amount) || 0;
      return `${value < 0 ? "-" : ""}$${Math.abs(value).toFixed(2)}`;
    },

    formatDate(dateString) {
      const date = new Date(dateString);
      return date.toLocaleDateString('en-US', {
        year: 'numeric',
        month: 'short',
        day: 'numeric'
      });
    },
  },
};
</script>

<style scoped>
.v-container {
  margin-top: -8px;
}
</style>
