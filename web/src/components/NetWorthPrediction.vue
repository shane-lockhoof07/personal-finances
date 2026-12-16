<template>
    <v-row>
    <v-col cols="12">
        <v-card elevation="16" class="mb-6">
        <v-card-title class="d-flex align-center">
            <span class="text-subtitle-1 text-sm-h6">Investment Growth Prediction (40 Years)</span>
            <v-spacer></v-spacer>
            <v-tooltip text="Edit preset defaults" location="top">
              <template v-slot:activator="{ props }">
                <v-btn
                  v-bind="props"
                  icon="mdi-pencil"
                  size="small"
                  variant="text"
                  @click="openPresetDialog(predictionKeys, 'Edit Investment Prediction Defaults')"
                ></v-btn>
              </template>
            </v-tooltip>
        </v-card-title>
        <v-card-text>
            <v-row>
            <v-col cols="6" md="4">
                <v-text-field
                v-model="monthlyContribution"
                label="Monthly"
                type="number"
                prefix="$"
                append-inner-icon="mdi-pencil"
                :rules="[val => !!val || 'Required', val => !isNaN(val) || 'Must be a number']"
                @update:model-value="recalculate"
                @click:append-inner="openPresetDialog(['prediction.monthlyContribution'], 'Edit Monthly Contribution Default')"
                ></v-text-field>
            </v-col>
            <v-col cols="6" md="4">
                <v-text-field
                v-model="currentInvestments"
                label="Invested now"
                type="number"
                prefix="$"
                :rules="[val => !!val || 'Required', val => !isNaN(val) || 'Must be a number']"
                @update:model-value="recalculate "
                ></v-text-field>
            </v-col>
            <v-col cols="6" md="4">
                <v-text-field
                v-model="endYear"
                label="End Year"
                type="number"
                append-inner-icon="mdi-pencil"
                @update:model-value="recalculate "
                @click:append-inner="openPresetDialog(['prediction.endYear'], 'Edit Projection End Year Default')"
                ></v-text-field>
            </v-col>
            </v-row>
            <v-row>
            <v-col cols="12" lg="8">
                <p v-if="loading">Loading data...</p>
                <base-line-chart
                v-else
                :data="predictionData"
                xField="year"
                :series="chartSeries"
                :colors="chartColors"
                :height="chartHeight"
                title="Investment Growth Projection"
                xAxisName="Year"
                yAxisName="Value ($)"
                :formatYAxis="shortMoney"
                :formatTooltip="fullMoney"
                />
            </v-col>
            <v-col cols="12" lg="4">
                <v-card variant="outlined" class="pa-4">
                <div class="text-subtitle-1 text-sm-h6 mb-3">Projection Summary</div>
                <template v-if="summaryValues.length > 0">
                    <v-row v-for="(rate, index) in returnRates" :key="index" class="mb-1">
                    <v-col cols="7">
                        <div class="d-flex align-center">
                        <div class="mr-2" :style="`width: 12px; height: 12px; border-radius: 50%; background-color: ${chartColors[index]}`"></div>
                        <span>{{ rate }}% Return</span>
                        </div>
                    </v-col>
                    <v-col cols="5" class="text-right font-weight-bold">
                        {{ shortMoney(summaryValues[index]) }}
                    </v-col>
                    </v-row>
                    <v-divider class="my-3"></v-divider>
                    <div class="text-caption mt-2">
                    Based on {{ shortMoney(currentInvestments) }} initial investment with {{ shortMoney(monthlyContribution) }} monthly contributions.
                    </div>
                </template>
                <div v-else class="text-body-2">
                    Set your parameters to see projected values.
                </div>
                </v-card>
            </v-col>

            </v-row>
        </v-card-text>
        </v-card>
    </v-col>
    </v-row>

    <!-- Stock Value Prediction Card -->
    <v-row>
    <v-col cols="12">
        <v-card elevation="16">
        <v-card-title class="d-flex align-center">
            <span class="text-subtitle-1 text-sm-h6">Investment &amp; Stock Projection ({{ annualStockGrowth }}% Annual Growth)</span>
            <v-spacer></v-spacer>
            <v-tooltip text="Edit preset defaults" location="top">
              <template v-slot:activator="{ props }">
                <v-btn
                  v-bind="props"
                  icon="mdi-pencil"
                  size="small"
                  variant="text"
                  @click="openPresetDialog(stockKeys, 'Edit Stock Projection Defaults')"
                ></v-btn>
              </template>
            </v-tooltip>
        </v-card-title>
        <v-card-text>
            <!-- Per-Company Stock Inputs -->
            <!-- The companies side by side, their fields two to a row on desktop:
                 one company per row (four wide rows each) was most of a phone screen. -->
            <v-row class="mb-2">
                <v-col v-for="company in companies" :key="company" cols="6">
                    <div class="pa-1 pa-sm-2">
                        <div class="text-subtitle-1 text-sm-h6 font-weight-bold mb-2">{{ company }}</div>
                        <v-row dense>
                            <v-col cols="12" md="6">
                                <v-text-field
                                    v-model="companyStockData[company].sharesCount"
                                    label="Shares"
                                    type="number"
                                    :rules="[val => !isNaN(val) || 'Must be a number']"
                                    @update:model-value="recalculate"
                                    :hint="`of ${formatNumber(getCompanyTotalShares(company))}`"
                                    persistent-hint
                                ></v-text-field>
                            </v-col>
                            <v-col cols="12" md="6">
                                <v-text-field
                                    v-model="companyStockData[company].shareValueAtIPO"
                                    label="IPO share price"
                                    type="number"
                                    prefix="$"
                                    :rules="[val => !isNaN(val) || 'Must be a number']"
                                    @update:model-value="recalculate"
                                ></v-text-field>
                            </v-col>
                            <v-col cols="12" md="6">
                                <v-text-field
                                    v-model="companyStockData[company].ipoYear"
                                    label="IPO year"
                                    type="number"
                                    :rules="[val => !isNaN(val) || 'Must be a number']"
                                    @update:model-value="recalculate"
                                ></v-text-field>
                            </v-col>
                            <v-col cols="12" md="6">
                                <div class="mt-1 d-flex flex-column">
                                    <div class="text-body-1 font-weight-bold">Vested: {{ formatNumber(getCompanyVestedShares(company)) }}</div>
                                    <div class="text-caption">As of {{ new Date().toLocaleDateString() }}</div>
                                </div>
                            </v-col>
                        </v-row>
                    </div>
                </v-col>
            </v-row>

            <v-row class="mt-4">
            <v-col cols="12" lg="8">
                <p v-if="stockLoading">Loading stock data...</p>
                <base-line-chart
                v-else-if="stockPredictionData.length > 0"
                :key="stockChartKey"
                :data="stockPredictionData"
                xField="year"
                :series="stockChartSeries"
                :colors="stockChartColors"
                :height="chartHeight"
                title="Combined Investment & Stock Growth (7% Annual Return)"
                xAxisName="Year"
                yAxisName="Value ($)"
                :formatYAxis="shortMoney"
                :formatTooltip="fullMoney"
                />
                <p v-else>No stock data available. Please check your inputs.</p>
            </v-col>
            <v-col cols="12" lg="4">
                <v-card variant="outlined" class="pa-4">
                <div class="text-subtitle-1 text-sm-h6 mb-3">Projected Stock Values</div>
                <template v-if="stockSummaryValues.length > 0">
                    <v-row v-for="(value, index) in stockSummaryValues" :key="index" class="mb-2">
                    <v-col cols="5" class="text-no-wrap">
                        <div class="d-flex align-center">
                        <div class="mr-2" :style="`width: 12px; height: 12px; border-radius: 50%; background-color: ${stockChartColors[index]}`"></div>
                        <span>{{ stockValueMultipliers[index] * 100 }}% of IPO</span>
                        </div>
                    </v-col>
                    <v-col cols="4" class="text-right font-weight-bold">
                        {{ shortMoney(value.total) }}
                    </v-col>
                    <v-col cols="3" class="text-right font-weight-bold">
                        +{{ shortMoney(value.stockAdded) }}
                    </v-col>
                    </v-row>
                </template>
                <div v-else class="text-body-2">
                    Set your parameters to see projected values.
                </div>
                </v-card>
            </v-col>
            </v-row>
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
  import { shortMoney, fullMoney } from '@/composables/chartFormat';
  import ApiRequests from '@/api/requests';
  import BaseLineChart from '@/components/BaseLineChart.vue';
  import PresetEditDialog from '@/components/PresetEditDialog.vue';

  import { useBreakpoints } from '@/composables/useBreakpoints';

  export default {

    setup() {

      return { chartHeight: useBreakpoints().chartHeight(500, 340) };

    },
    name: 'NetWorthPrediction',
    components: {
      BaseLineChart,
      PresetEditDialog
    },
    props: {
      parentNetWorthData: {
        type: Object,
        default: () => ({})
      }
    },
    data() {
      return {
        // Investment prediction data
        netWorthData: {},
        loading: true,
        monthlyContribution: 1000,
        currentInvestments: 0,
        returnRates: [3, 5, 7, 9, 11],
        chartColors: ['#e74c3c', '#f39c12', '#2ecc71', '#3498db', '#9b59b6'],
        predictionData: [],
        summaryValues: [],
        endYear: 2060,

        // Stock prediction data
        stockLoading: true,
        stockLoadingError: null,
        companies: [],
        companyShares: {},
        companyStockData: {},
        stockValueMultipliers: [0.5, 0.75, 1.0, 1.25, 1.5],
        stockChartColors: ['#e74c3c', '#f39c12', '#2ecc71', '#3498db', '#9b59b6'],
        stockPredictionData: [],
        stockSummaryValues: [],
        stockVestingData: {},
        // Bumped on each recalculate to force the combined stock chart to fully
        // remount, so it always reflects the latest inputs.
        stockChartKey: 0,

        // Stock projection defaults (overridable via Settings presets)
        defaultIpoShareValue: 20,
        defaultIpoYear: 2032,
        annualStockGrowth: 7,

        // PresetEditDialog state
        presetDialog: false,
        presetDialogKeys: [],
        presetDialogTitle: ''
      };
    },
    computed: {
      predictionKeys() {
        return [
          'prediction.monthlyContribution',
          'prediction.returnRates',
          'prediction.endYear',
          'colors.predictionScenarios'
        ];
      },
      stockKeys() {
        return [
          'prediction.stockValueMultipliers',
          'prediction.ipoShareValue',
          'prediction.ipoYear',
          'prediction.annualStockGrowth',
          'colors.predictionScenarios'
        ];
      },
      chartSeries() {
        return this.returnRates.map(rate => ({
          name: `${rate}% Return`,
          field: `rate${rate}`
        }));
      },
      yearsArray() {
        const currentYear = new Date().getFullYear();
        return Array.from({ length: 41 }, (_, i) => currentYear + i);
      },
      stockChartSeries() {
        return this.stockValueMultipliers.map(multiplier => ({
          name: `${multiplier * 100}% of IPO Value`,
          field: `value${multiplier * 100}`
        }));
      },
      investmentYearsArray() {
        const currentYear = new Date().getFullYear();
        const endYear = parseInt(this.endYear);
        return Array.from(
          { length: endYear - currentYear + 1 }, 
          (_, i) => currentYear + i
        );
      },
      stockYearsArray() {
        const currentYear = new Date().getFullYear();
        const endYear = parseInt(this.endYear);
        return Array.from(
          { length: endYear - currentYear + 1 }, 
          (_, i) => currentYear + i
        );
      }
    },
    async created() {
      try {
        await this.loadPresets();
        await Promise.all([
          this.getNetWorthData(),
          this.getStockVestingData()
        ]);
        
        this.initializeCurrentInvestment();
        this.calculatePredictions();
        
        this.initializeStockData();
        this.calculateStockPredictions();
      } catch (error) {
        console.error("Error initializing data:", error);
      } finally {
        this.loading = false;
        this.stockLoading = false;
      }
    },
    methods: {
      shortMoney,
      fullMoney,
      async loadPresets() {
        // Seed projection defaults from saved settings; fall back to the
        // literals in data() if the request fails.
        try {
          const response = await ApiRequests.getSettings();
          this.applyPresetValues(response.data?.values || {});
        } catch (error) {
          console.error('Failed to load prediction presets:', error);
        }
      },

      // Apply a { key: value } map onto local projection fields.
      applyPresetValues(v) {
        if (v['prediction.monthlyContribution'] != null) this.monthlyContribution = v['prediction.monthlyContribution'];
        if (Array.isArray(v['prediction.returnRates'])) this.returnRates = v['prediction.returnRates'];
        if (v['prediction.endYear'] != null) this.endYear = v['prediction.endYear'];
        if (Array.isArray(v['prediction.stockValueMultipliers'])) this.stockValueMultipliers = v['prediction.stockValueMultipliers'];
        if (v['prediction.ipoShareValue'] != null) this.defaultIpoShareValue = v['prediction.ipoShareValue'];
        if (v['prediction.ipoYear'] != null) this.defaultIpoYear = v['prediction.ipoYear'];
        if (v['prediction.annualStockGrowth'] != null) this.annualStockGrowth = v['prediction.annualStockGrowth'];
        if (Array.isArray(v['colors.predictionScenarios'])) {
          this.chartColors = v['colors.predictionScenarios'];
          this.stockChartColors = v['colors.predictionScenarios'];
        }
      },

      openPresetDialog(keys, title) {
        this.presetDialogKeys = keys;
        this.presetDialogTitle = title;
        this.presetDialog = true;
      },

      // Apply saved presets in place and recompute both projections.
      onPresetsSaved(updated) {
        this.applyPresetValues(updated);
        this.calculatePredictions();
        this.calculateStockPredictions();
        // Force the combined stock chart to remount after preset edits too.
        this.stockChartKey += 1;
      },

      get7PercentReturnValue() {
        const sevenPercentIndex = this.returnRates.findIndex(rate => rate === 7);
        return sevenPercentIndex >= 0 && this.summaryValues.length > sevenPercentIndex 
          ? this.summaryValues[sevenPercentIndex] 
          : 0;
      },
      
      getDifferenceClass(value) {
        const difference = value - this.get7PercentReturnValue();
        if (difference > 0) return 'green--text';
        if (difference < 0) return 'red--text';
        return '';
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
      
      initializeCurrentInvestment() {
        if (this.parentNetWorthData && Object.keys(this.parentNetWorthData).length > 0) {
          this.currentInvestments = this.getMostRecentInvestmentValue(this.parentNetWorthData);
          return;
        }
        
        if (this.netWorthData && Object.keys(this.netWorthData).length > 0) {
          this.currentInvestments = this.getMostRecentInvestmentValue(this.netWorthData);
        }
      },
      
      getMostRecentInvestmentValue(data) {
        const months = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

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
      
      calculatePredictions() {
        this.predictionData = [];
        this.summaryValues = [];
        
        const currentYear = new Date().getFullYear();
        const targetYear = parseInt(this.endYear);
        const years = targetYear - currentYear;
        const monthly = parseFloat(this.monthlyContribution);
        const startingAmount = parseFloat(this.currentInvestments);
        
        this.returnRates.forEach((rate, rateIndex) => {
          let yearlyValues = [];
          const rateDecimal = rate / 100;
          let currentValue = startingAmount;
          
          for (let i = 0; i <= this.investmentYearsArray.length; i++) {
            if (i === 0) {
              yearlyValues.push(currentValue);
              continue;
            }
            
            const annualContribution = monthly * 12;
            currentValue = currentValue * (1 + rateDecimal) + annualContribution;
            yearlyValues.push(currentValue);
          }
          
          this.summaryValues[rateIndex] = yearlyValues[yearlyValues.length - 1];
        });
        
        this.predictionData = this.investmentYearsArray.map((year, index) => {
          const dataPoint = { year };
          
          this.returnRates.forEach((rate, rateIndex) => {
            const fieldName = `rate${rate}`;
            const startingAmount = parseFloat(this.currentInvestments);
            const monthly = parseFloat(this.monthlyContribution);
            const rateDecimal = rate / 100;
            
            if (index === 0) {
              dataPoint[fieldName] = startingAmount;
            } else {
              const annualContribution = monthly * 12;
              let currentValue = startingAmount;
              
              for (let i = 1; i <= index; i++) {
                currentValue = currentValue * (1 + rateDecimal) + annualContribution;
              }
              
              dataPoint[fieldName] = currentValue;
            }
          });
          
          return dataPoint;
        });
      },
      
      recalculate() {
        this.calculatePredictions();
        this.calculateStockPredictions();
        // Force the combined stock chart to remount so it can't keep stale state.
        this.stockChartKey += 1;
      },
      
      async getStockVestingData() {
        this.stockLoading = true;
        this.stockLoadingError = null;
        try {
          const response = await ApiRequests.getStockVestingSchedule();
          if (response && response.data) {
            this.stockVestingData = response.data;
            this.companies = response.data.companies || [];
            this.companyShares = response.data.company_shares || {};

            // Initialize stock data for each company
            this.companies.forEach(company => {
              if (!(company in this.companyStockData)) {
                const vestedShares = this.companyShares[company]?.vested_shares || 0;
                this.companyStockData[company] = {
                  sharesCount: vestedShares,
                  shareValueAtIPO: this.defaultIpoShareValue,
                  ipoYear: this.defaultIpoYear
                };
              }
            });
          }
        } catch (error) {
          console.error("Failed to get stock vesting data:", error);
          this.stockLoadingError = "Error loading stock data";
        } finally {
          this.stockLoading = false;
        }
      },

      initializeStockData() {
        // Data is already initialized in getStockVestingData
      },

      getCompanyVestedShares(company) {
        return this.companyShares[company]?.vested_shares || 0;
      },

      getCompanyTotalShares(company) {
        return this.companyShares[company]?.total_shares || 0;
      },
      
      calculateStockPredictions() {
        this.stockPredictionData = [];
        this.stockSummaryValues = [];

        const monthly = parseFloat(this.monthlyContribution);
        const startingAmount = parseFloat(this.currentInvestments);
        const annualGrowthRate = parseFloat(this.annualStockGrowth) / 100; // annual growth %

        // Calculate investment values over time
        const investmentValues = [];
        let currentInvestmentValue = startingAmount;

        for (let i = 0; i <= this.stockYearsArray.length; i++) {
          if (i === 0) {
            investmentValues.push(currentInvestmentValue);
          } else {
            const annualContribution = monthly * 12;
            currentInvestmentValue = currentInvestmentValue * (1 + annualGrowthRate) + annualContribution;
            investmentValues.push(currentInvestmentValue);
          }
        }

        // Calculate combined stock value for all companies
        this.stockPredictionData = this.stockYearsArray.map((year, yearIndex) => {
          const dataPoint = { year };
          const investmentValue = investmentValues[yearIndex];

          this.stockValueMultipliers.forEach(multiplier => {
            const fieldName = `value${multiplier * 100}`;
            let totalStockValue = 0;

            // Sum stock value across all companies
            this.companies.forEach(company => {
              const companyData = this.companyStockData[company];
              if (!companyData) return;

              const targetIPOYear = parseInt(companyData.ipoYear);
              const shareValue = parseFloat(companyData.shareValueAtIPO);
              const shares = parseInt(companyData.sharesCount);

              if (isNaN(targetIPOYear) || isNaN(shareValue) || isNaN(shares)) {
                return;
              }

              // Only add stock value if IPO has occurred
              if (year >= targetIPOYear) {
                const yearsSinceIPO = year - targetIPOYear;
                const growthFactor = Math.pow(1 + annualGrowthRate, yearsSinceIPO);
                const valuePerShare = shareValue * multiplier * growthFactor;
                totalStockValue += valuePerShare * shares;
              }
            });

            dataPoint[fieldName] = investmentValue + totalStockValue;
          });

          return dataPoint;
        });

        // Summary for the final year. Build a fresh array and reassign it (rather
        // than mutating indices) so the summary panel reliably re-renders. Each
        // entry carries the scenario total AND the stock's added value over
        // investing alone — measured against THIS chart's own investment-only
        // baseline (final investmentValues), so it is consistent and never
        // spuriously negative.
        const lastYearIndex = this.stockPredictionData.length - 1;
        if (lastYearIndex >= 0) {
          const lastYearData = this.stockPredictionData[lastYearIndex];
          const investmentOnlyFinal = investmentValues[lastYearIndex] || 0;
          this.stockSummaryValues = this.stockValueMultipliers.map((multiplier) => {
            const total = lastYearData[`value${multiplier * 100}`] || 0;
            return {
              total,
              stockAdded: total - investmentOnlyFinal,
            };
          });
        } else {
          this.stockSummaryValues = [];
        }
      },
            
      formatCurrency(value) {
        return new Intl.NumberFormat('en-US', {
          maximumFractionDigits: 0
        }).format(Math.round(value));
      },
      
      formatNumber(value) {
        return new Intl.NumberFormat('en-US').format(value);
      },
      
      formatCurrencyForAxis(value) {
        const formattedValue = this.formatCurrency(value);
        if (value >= 1000000) {
          if (value >= 1000000000) {
            const billions = (value / 1000000000).toFixed(2);
            return `$${formattedValue} ($${billions}B)`;
          } else {
            const millions = (value / 1000000).toFixed(2);
            return `$${formattedValue} ($${millions}M)`;
          }
        }
        return '$' + formattedValue;
      }
    },
    watch: {
      parentNetWorthData: {
        handler(newVal) {
          if (newVal && Object.keys(newVal).length > 0) {
            this.initializeCurrentInvestment();
            this.calculatePredictions();
          }
        },
        deep: true
      }
    }
  };
  </script>