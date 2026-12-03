<template>
  <v-container fluid>
    <v-row justify="center">
      <v-col cols="12">
        <v-card rounded="lg" elevation="16">
          <v-card-title class="text-h4" align="center">
            Monthly Financial Report
          </v-card-title>
          <v-card-text>
            <v-row justify="center" align="center">
              <v-col cols="12" md="3">
                <v-autocomplete
                  label="Select Month"
                  v-model="selectedMonth"
                  :items="months"
                  outlined
                  dense
                >
                </v-autocomplete>
              </v-col>
              <v-col cols="12" md="3">
                <v-autocomplete
                  label="Select Year"
                  v-model="selectedYear"
                  :items="years"
                  outlined
                  dense
                >
                </v-autocomplete>
              </v-col>
              <v-col cols="12" md="3">
                <v-btn
                  color="primary"
                  :loading="sendingEmail"
                  :disabled="!selectedMonth || !selectedYear || !reportData"
                  @click="sendReportEmail"
                  block
                >
                  Send Report Email
                </v-btn>
              </v-col>
            </v-row>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>

    <!-- Report Content Area -->
    <v-row justify="center" v-if="selectedMonth && selectedYear">
      <v-col cols="12">
        <v-card rounded="lg" elevation="16" class="mt-4">
          <v-card-title class="text-h5">
            Monthly Report for {{ selectedMonth }}, {{ selectedYear }}
          </v-card-title>

          <v-card-text>
            <v-progress-circular
              v-if="reportLoading"
              indeterminate
              color="primary"
              class="mx-auto d-block"
            ></v-progress-circular>

            <div v-else-if="reportData">
              <!-- Cash Flow Sankey Diagram -->
              <v-row v-if="reportData.sankey_data">
                <v-col cols="12">
                  <sankey-chart
                    ref="sankeyChart"
                    :sankey-data="reportData.sankey_data"
                    :height="sankeyChartHeight"
                  />
                </v-col>
              </v-row>

              <!-- Pie Charts Row -->
              <v-row
                v-if="
                  reportData.category_spending &&
                  reportData.category_spending.length > 0
                "
                class="mt-6"
                dense
              >
                <!-- Left Column - Current Month Pie Chart -->
                <v-col cols="12" md="6" class="px-2">
                  <spending-pie-chart
                    ref="pieCurrentChart"
                    :category-data="reportData.category_spending"
                    :title="`${selectedMonth} ${selectedYear}`"
                    :height="pieChartHeight"
                  />
                </v-col>

                <!-- Right Column - 12-Month Average Pie Chart -->
                <v-col cols="12" md="6" class="px-2">
                  <spending-pie-chart
                    ref="pie12moChart"
                    v-if="reportData.category_spending_12mo_avg"
                    :category-data="reportData.category_spending_12mo_avg"
                    :title="`12-Month Average`"
                    :height="pieChartHeight"
                  />
                </v-col>
              </v-row>

              <!-- Net Worth Bar Chart -->
              <v-row
                v-if="
                  reportData.net_worth_history &&
                  reportData.net_worth_history.length > 0
                "
                class="mt-6"
              >
                <v-col cols="12">
                  <net-worth-bar-chart
                    ref="netWorthBarChart"
                    :net-worth-data="reportData.net_worth_history"
                    :title="`Net Worth Trend (12 Months)`"
                    :height="barChartHeight"
                  />
                </v-col>
              </v-row>

              <!-- Coast Fire Projection -->
              <v-row v-if="reportData.coast_fire" class="mt-4">
                <v-col cols="12" class="text-center">
                  <h3 class="text-h6">
                    <template v-if="reportData.coast_fire.coast_fire_year">
                      Coast Fire Projected:
                      {{ reportData.coast_fire.coast_fire_year }} for ${{
                        reportData.coast_fire.annual_spending.toLocaleString()
                      }}
                      in today's dollars
                    </template>
                    <template v-else>
                      Coast Fire: Not achievable by 2060 with current
                      investments (need ${{
                        reportData.coast_fire.nest_egg_needed.toLocaleString()
                      }})
                    </template>
                  </h3>
                </v-col>
              </v-row>

              <!-- Divider -->
              <v-row class="mt-6">
                <v-col cols="12">
                  <v-divider></v-divider>
                </v-col>
              </v-row>

              <!-- Spending Analysis Section -->
              <v-row class="mt-4">
                <v-col cols="12">
                  <h3 class="text-h6 mb-4">Spending Analysis</h3>
                </v-col>
              </v-row>

              <!-- Two Column Layout -->
              <v-row>
                <!-- Left Column - Spending by Category Table -->
                <v-col cols="12" md="6">
                  <h4 class="text-subtitle-1 mb-3">Spending by Category</h4>
                  <v-table density="compact">
                    <thead>
                      <tr>
                        <th class="text-left">Category</th>
                        <th class="text-right">Spent</th>
                        <th class="text-right">Budget</th>
                        <th class="text-right">Monthly to Budget</th>
                        <th class="text-right">Annual Remaining</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr
                        v-for="cat in reportData.category_spending"
                        :key="cat.category"
                      >
                        <td class="text-left">
                          {{ toProperCase(cat.category) }}
                        </td>
                        <td class="text-right">
                          ${{ cat.spent.toLocaleString() }}
                        </td>
                        <td class="text-right">
                          ${{ cat.budget.toLocaleString() }}
                        </td>
                        <td class="text-right">
                          ${{ cat.monthly_to_budget.toLocaleString() }}
                        </td>
                        <td class="text-right">
                          ${{ cat.annual_remaining.toLocaleString() }}
                        </td>
                      </tr>
                    </tbody>
                  </v-table>
                </v-col>

                <!-- Right Column - Top Transactions by Category -->
                <v-col cols="12" md="6">
                  <h4 class="text-subtitle-1 mb-3">
                    Top Transactions by Category
                  </h4>
                  <div
                    v-for="cat in reportData.category_spending"
                    :key="'trans-' + cat.category"
                  >
                    <div
                      v-if="
                        reportData.top_transactions[cat.category] &&
                        reportData.top_transactions[cat.category].length > 0
                      "
                    >
                      <h4 class="text-subtitle-1 mt-4 mb-2">
                        {{ toProperCase(cat.category) }}
                      </h4>
                      <v-table density="compact">
                        <thead>
                          <tr>
                            <th class="text-left">Vendor</th>
                            <th class="text-right">Amount</th>
                          </tr>
                        </thead>
                        <tbody>
                          <tr
                            v-for="(trans, idx) in reportData.top_transactions[
                              cat.category
                            ]"
                            :key="idx"
                          >
                            <td class="text-left">{{ trans.vendor }}</td>
                            <td class="text-right">
                              ${{ Math.abs(trans.amount).toLocaleString() }}
                            </td>
                          </tr>
                        </tbody>
                      </v-table>
                    </div>
                  </div>
                </v-col>
              </v-row>

              <!-- Net Worth Section -->
              <v-row class="mt-6">
                <v-col cols="12">
                  <h3 class="text-h6 mb-4">Net Worth</h3>
                </v-col>
              </v-row>

              <v-row>
                <v-col cols="12">
                  <div style="overflow-x: auto">
                    <v-table density="compact">
                      <thead>
                        <tr>
                          <th class="text-left"></th>
                          <th
                            v-for="month in reportData.net_worth_history"
                            :key="month.month + month.year"
                            class="text-right"
                          >
                            {{ month.month }}
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr>
                          <td class="text-left font-weight-bold">
                            Investments
                          </td>
                          <td
                            v-for="month in reportData.net_worth_history"
                            :key="'inv-' + month.month + month.year"
                            class="text-right"
                          >
                            ${{ month.investments.toLocaleString() }}
                          </td>
                        </tr>
                        <tr>
                          <td class="text-left font-weight-bold">Savings</td>
                          <td
                            v-for="month in reportData.net_worth_history"
                            :key="'sav-' + month.month + month.year"
                            class="text-right"
                          >
                            ${{ month.savings.toLocaleString() }}
                          </td>
                        </tr>
                      </tbody>
                    </v-table>
                  </div>
                </v-col>
              </v-row>
            </div>

            <p v-else class="text-center text-body-1">
              No data available for {{ selectedMonth }} {{ selectedYear }}
            </p>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>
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
  </v-container>
</template>

<script>
import { computed } from 'vue';
import ApiRequests from "@/api/requests";
import SpendingPieChart from "@/components/SpendingPieChart.vue";
import SankeyChart from "@/components/SankeyChart.vue";
import NetWorthBarChart from "@/components/NetWorthBarChart.vue";
import { useBreakpoints } from "@/composables/useBreakpoints";

export default {
  name: "Reports",
  components: {
    SpendingPieChart,
    SankeyChart,
    NetWorthBarChart,
  },
  setup() {
    const { isMobile, isDesktop } = useBreakpoints();
    const sankeyChartHeight = computed(() => isMobile.value ? '500px' : '800px');
    const pieChartHeight = computed(() => isMobile.value ? '350px' : '500px');
    const barChartHeight = computed(() => isMobile.value ? '350px' : '450px');

    return {
      isMobile,
      isDesktop,
      sankeyChartHeight,
      pieChartHeight,
      barChartHeight,
    };
  },
  data() {
    return {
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
      reportData: null,
      reportLoading: false,
      sendingEmail: false,
      selectedMonth: null,
      selectedYear: null,
      years: [],
      snackbar: {
        show: false,
        text: "",
        color: "success",
        timeout: 4000,
      },
    };
  },

  watch: {
    selectedMonth() {
      if (this.selectedMonth && this.selectedYear) {
        this.fetchReportData();
      }
    },
    selectedYear() {
      if (this.selectedMonth && this.selectedYear) {
        this.fetchReportData();
      }
    },
  },

  created() {
    this.initializeYears();
    this.setCurrentMonthYear();
  },

  mounted() {
    this.fetchReportData();
  },

  methods: {
    initializeYears() {
      const currentYear = new Date().getFullYear();
      // Include years from 2025 to current year
      for (let y = currentYear; y >= 2025; y--) {
        this.years.push(y.toString());
      }
    },

    setCurrentMonthYear() {
      const now = new Date();
      this.selectedMonth = this.months[now.getMonth()];
      this.selectedYear = now.getFullYear().toString();
    },

    async fetchReportData() {
      if (!this.selectedMonth || !this.selectedYear) {
        return;
      }

      this.reportLoading = true;
      try {
        const response = await ApiRequests.getMonthlyReport(
          this.selectedMonth,
          this.selectedYear,
        );
        this.reportData = response.data;
      } catch (error) {
        console.error("Error fetching report data:", error);
        this.reportData = null;
      } finally {
        this.reportLoading = false;
      }
    },

    toProperCase(str) {
      return str
        .split(" ")
        .map(
          (word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase(),
        )
        .join(" ");
    },

    async sendReportEmail() {
      if (!this.selectedMonth || !this.selectedYear || !this.reportData) {
        return;
      }

      this.sendingEmail = true;

      try {
        // Wait a moment for charts to be fully rendered
        await new Promise((resolve) => setTimeout(resolve, 500));

        // Export chart images
        const chartImages = {};

        if (this.$refs.sankeyChart) {
          chartImages.sankey_image = this.$refs.sankeyChart.exportAsImage();
        }

        if (this.$refs.pieCurrentChart) {
          chartImages.pie_current_image =
            this.$refs.pieCurrentChart.exportAsImage();
        }

        if (this.$refs.pie12moChart) {
          chartImages.pie_12mo_image =
            this.$refs.pie12moChart.exportAsImage();
        }

        if (this.$refs.netWorthBarChart) {
          chartImages.net_worth_bar_image =
            this.$refs.netWorthBarChart.exportAsImage();
        }

        // Send email request
        const response = await ApiRequests.sendMonthlyReportEmail({
          month: this.selectedMonth,
          year: this.selectedYear,
          ...chartImages,
        });

        if (response.data.status === "success") {
          this.showNotification(
            `Report email sent successfully for ${this.selectedMonth} ${this.selectedYear}!`,
          );
        } else {
          this.showNotification(
            `Failed to send email: ${response.data.message}`,
            "error",
          );
        }
      } catch (error) {
        console.error("Error sending report email:", error);
        this.showNotification(
          "An error occurred while sending the email. Please try again.",
          "error",
        );
      } finally {
        this.sendingEmail = false;
      }
    },

    showNotification(text, color = "success") {
      this.snackbar.text = text;
      this.snackbar.color = color;
      this.snackbar.show = true;
    },
  },
};
</script>

<style scoped>
.v-container {
  margin-top: 0px;
}
</style>
