<template>
    <v-container fluid>
        <v-row justify="end">
            <v-col cols="12" sm="6" md="3">
                <v-autocomplete
                    label="Select Year to Display"
                    v-model="selectedYear"
                    :items="years"
                >
                </v-autocomplete>
            </v-col>
        </v-row>
        <v-row justify="center">
            <v-col cols="12">
                <v-card rounded="lg" elevation="16">
                    <v-card-title align="center">
                        Spending by Month YTD, Average Net ${{ avgNet[selectedYear] }}
                    </v-card-title>
                    <v-card-text>
                        <bar-chart
                            :data="spendingYearToDateMonth"
                            category-field="month"
                            :value-fields="['spending', 'budget']"
                            :series-names="['Actual', 'Budget']"
                            :colors="['#ccccccff', '#fd9223ff']"
                            :height="chartHeight"
                            legend-text-color="#FFFFFF"
                            :clickable="true"
                            @bar-click="handleMonthClick"
                        />
                    </v-card-text>
                </v-card>
            </v-col>
        </v-row>
        <v-row justify="center">
            <v-col cols="12">
                <v-card rounded="lg" elevation="16">
                    <v-card-title align="center">
                        Spending by Category YTD
                    </v-card-title>
                    <v-card-text>
                        <bar-chart
                            :data="spendingYearToDateCat"
                            category-field="category"
                            :value-fields="['spending', 'budget']"
                            :series-names="['Actual', 'Budget']"
                            :colors="['#ccccccff', '#fd9223ff']"
                            :height="chartHeight"
                            legend-text-color="#FFFFFF"
                            :clickable="true"
                            @bar-click="handleCategoryClick"
                        />
                    </v-card-text>
                </v-card>
            </v-col>
        </v-row>
        <v-row justify="center">
            <v-col cols="12">
                <v-card rounded="lg" elevation="16">
                    <v-card-title align="center">
                        50/30/20 Spending
                    </v-card-title>
                    <v-card-text>
                        <fifty-thirty-twenty-pie-chart
                            :data="fiftyThirtyTwentyData"
                            :height="chartHeight"
                        />
                    </v-card-text>
                </v-card>
            </v-col>
        </v-row>

        <!-- Month Spending Dialog - Shows categories for a specific month -->
        <v-dialog v-model="monthDialog" max-width="800px" scrollable>
            <v-card>
                <v-card-title class="text-h5">
                    {{ selectedMonth }} {{ selectedYear }}
                </v-card-title>
                <v-divider></v-divider>
                <v-card-text style="max-height: 500px">
                    <v-progress-circular
                        v-if="monthDataLoading"
                        indeterminate
                        color="primary"
                    ></v-progress-circular>
                    <v-list v-else>
                        <v-list-item
                            v-for="(item, index) in monthCategoryData"
                            :key="item.category"
                            :class="{ 'border-bottom': index < monthCategoryData.length - 1 }"
                        >
                            <v-list-item-content>
                                <v-list-item-title>
                                    {{ toProperCase(item.category) }}
                                </v-list-item-title>
                                <v-list-item-subtitle>
                                    Budget: ${{ item.budget }}
                                </v-list-item-subtitle>
                            </v-list-item-content>
                            <template v-slot:append>
                                <div class="text-h6">
                                    ${{ item.spending }}
                                </div>
                            </template>
                        </v-list-item>
                    </v-list>
                </v-card-text>
                <v-divider></v-divider>
                <v-card-actions>
                    <v-spacer></v-spacer>
                    <v-btn color="primary" text @click="monthDialog = false">
                        Close
                    </v-btn>
                </v-card-actions>
            </v-card>
        </v-dialog>

        <!-- Category Spending Dialog - Shows months for a specific category -->
        <v-dialog v-model="categoryDialog" max-width="800px" scrollable>
            <v-card>
                <v-card-title class="text-h5">
                    {{ selectedCategoryName }}: ${{ selectedCategoryBudget }}
                </v-card-title>
                <v-divider></v-divider>
                <v-card-text style="max-height: 500px">
                    <v-progress-circular
                        v-if="categoryDataLoading"
                        indeterminate
                        color="primary"
                    ></v-progress-circular>
                    <v-list v-else>
                        <v-list-item
                            v-for="(item, index) in categoryMonthData"
                            :key="item.month"
                            :class="{ 'border-bottom': index < categoryMonthData.length - 1 }"
                        >
                            <v-list-item-content>
                                <v-list-item-title>
                                    {{ item.month }}
                                </v-list-item-title>
                            </v-list-item-content>
                            <template v-slot:append>
                                <div class="text-h6">
                                    ${{ item.spending }}
                                </div>
                            </template>
                        </v-list-item>
                    </v-list>
                </v-card-text>
                <v-divider></v-divider>
                <v-card-actions>
                    <v-spacer></v-spacer>
                    <v-btn color="primary" text @click="categoryDialog = false">
                        Close
                    </v-btn>
                </v-card-actions>
            </v-card>
        </v-dialog>
    </v-container>
</template>

<script>
import ApiRequests from "@/api/requests";
import BarChart from '@/components/BarChart.vue'
import FiftyThirtyTwentyPieChart from '@/components/FiftyThirtyTwentyPieChart.vue'

import { useBreakpoints } from '@/composables/useBreakpoints';

export default {

  setup() {

    return { chartHeight: useBreakpoints().chartHeight(500, 340) };

  },
    name: 'YearToDateSpending',
    components: {
        BarChart,
        FiftyThirtyTwentyPieChart,
    },
    data() {
        return {
            avgNet: {},
            categories: {},
            fiftyThirtyTwentyAll: {},
            categoryDialog: false,
            categoryDataLoading: false,
            categoryMonthData: [],
            catSpendingData: null,
            monthCategoryData: [],
            monthDataLoading: false,
            monthDialog: false,
            orderedCategories: [],
            selectedCategoryBudget: 0,
            selectedCategoryName: '',
            selectedMonth: '',
            selectedYear: new Date().getFullYear().toString(),
            spendingData: null,
            spendingLoading: false,
            years: []
        }
    },

    watch: {
        years() {
            const currentYear = new Date().getFullYear().toString();
            if (!this.years.includes(currentYear)) {
                this.years.push(currentYear);
            }
        }
    },

    computed: {
        spendingYearToDateMonth() {
            if (!this.spendingData || 
                !this.spendingData[this.selectedYear]) {
                return  [{'month': '', 'spending': 0, 'budget': 0}];
            }
            return Object.entries(this.spendingData[this.selectedYear]).map(([month, amount]) => ({
                month: month,
                spending: amount[0],
                budget: amount[1]
            }));
        },

        spendingYearToDateCat() {
            if (!this.catSpendingData || 
                !this.catSpendingData[this.selectedYear]) {
                return  [{'category': '', 'spending': 0, 'budget': 0}];
            }
            return Object.entries(this.catSpendingData[this.selectedYear]).map(([category, amount]) => ({
                category: this.toProperCase(category),
                spending: amount[0],
                budget: amount[1]
            }));
        },

        fiftyThirtyTwentyData() {
            return this.fiftyThirtyTwentyAll[this.selectedYear] ||
                { needs: 0, wants: 0, savings: 0, income: 0 };
        }
    },

    mounted() {
        this.spendingLoading = true;
        this.sortedCategories();
        this.getSpendingYearToDate();
        this.getSpendingYearToDateCategorized();
        this.getFiftyThirtyTwenty();
    },

    methods: {
        async getCategories() {
            try {
                const response = await ApiRequests.getCategories();
                this.categories = response.data;
                return response.data;
            } catch (e) {
                console.log("failed", e);
            }
        },

        async sortedCategories() {
            await this.getCategories();
            this.orderedCategories = Array(Object.keys(this.categories).length).fill(null);
            Object.entries(this.categories).forEach(([category, rank]) => {
                let position = rank - 1
                this.orderedCategories[position] = category;
            });
        },

        async getSpendingYearToDate() {
            const response = await ApiRequests.getSpendingYearToDate();
            this.spendingData = response.data.spending;
            this.years = Object.keys(this.spendingData);
            this.avgNet = response.data.avg;
        },

        async getSpendingYearToDateCategorized() {
            const response = await ApiRequests.getSpendingYearToDateCategorized();
            this.catSpendingData = response.data;
            this.spendingLoading = false;
        },

        async getFiftyThirtyTwenty() {
            try {
                const response = await ApiRequests.getFiftyThirtyTwenty();
                this.fiftyThirtyTwentyAll = response.data;
            } catch (e) {
                console.log("failed", e);
            }
        },

        toProperCase(str) {
            return str.split(' ')
                .map(word => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase())
                .join(' ');
        },

        async handleMonthClick(event) {
            this.selectedMonth = event.category; // The month name
            this.monthDialog = true;
            this.monthDataLoading = true;

            try {
                const response = await ApiRequests.getSpendingByCategoryForMonth(
                    this.selectedMonth,
                    this.selectedYear
                );
                this.monthCategoryData = response.data.categories;
            } catch (error) {
                console.error("Error fetching month category data:", error);
                this.monthCategoryData = [];
            } finally {
                this.monthDataLoading = false;
            }
        },

        async handleCategoryClick(event) {
            this.selectedCategoryName = event.category;
            this.categoryDialog = true;
            this.categoryDataLoading = true;

            try {
                const categoryLower = event.category.toLowerCase();
                const response = await ApiRequests.getSpendingByMonthForCategory(
                    categoryLower,
                    this.selectedYear
                );
                this.categoryMonthData = response.data.months;
                this.selectedCategoryBudget = response.data.budget_amount;
            } catch (error) {
                console.error("Error fetching category month data:", error);
                this.categoryMonthData = [];
            } finally {
                this.categoryDataLoading = false;
            }
        }
    }
}
</script>