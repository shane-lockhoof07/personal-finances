<template>
  <v-container fluid>
    <v-row>
      <v-col cols="12">
        <v-card elevation="16">
          <v-card-title>Annual Balance Sheet</v-card-title>
          <v-progress-linear
            :active="loading"
            :indeterminate="loading"
            color="primary"
          ></v-progress-linear>
          <v-card-text>
            <v-table class="balance-sheet-table">
              <thead>
                <tr>
                  <th rowspan="2" style="width: 50px"></th>
                  <th rowspan="2" style="width: 250px">Category</th>
                  <th
                    v-for="year in years"
                    :key="year"
                    colspan="2"
                    class="text-center year-header"
                  >
                    {{ year }}
                  </th>
                  <th rowspan="2" style="width: 100px"></th>
                </tr>
                <tr>
                  <template v-for="year in years" :key="`subheader-${year}`">
                    <th class="text-right sub-header">Liquid</th>
                    <th class="text-right sub-header">Total</th>
                  </template>
                </tr>
              </thead>
              <tbody>
                <!-- Net Worth Row (Top Level) -->
                <tr
                  class="net-worth-row expandable-row"
                  @click="toggleNetWorthExpanded"
                >
                  <td>
                    <v-icon>
                      {{
                        netWorthExpanded ? "mdi-chevron-up" : "mdi-chevron-down"
                      }}
                    </v-icon>
                  </td>
                  <td class="font-weight-bold">Net Worth</td>
                  <template v-for="year in years" :key="`nw-${year}`">
                    <td class="text-right font-weight-bold year-border-left">
                      {{ formatCurrency(getLiquidNetWorth(year)) }}
                    </td>
                    <td class="text-right font-weight-bold">
                      {{ formatCurrency(getTotalNetWorth(year)) }}
                    </td>
                  </template>
                  <td></td>
                </tr>

                <template v-if="netWorthExpanded">
                  <!-- Assets Row (Second Level) -->
                  <tr
                    class="assets-row expandable-row"
                    @click="toggleAssetsExpanded"
                  >
                    <td class="pl-6">
                      <v-icon>
                        {{
                          assetsExpanded ? "mdi-chevron-up" : "mdi-chevron-down"
                        }}
                      </v-icon>
                    </td>
                    <td class="pl-4">Assets</td>
                    <template v-for="year in years" :key="`assets-${year}`">
                      <td class="text-right year-border-left">
                        {{ formatCurrency(getLiquidAssets(year)) }}
                      </td>
                      <td class="text-right">
                        {{ formatCurrency(getTotalAssets(year)) }}
                      </td>
                    </template>
                    <td></td>
                  </tr>

                  <!-- Asset Categories (Third Level) -->
                  <template v-if="assetsExpanded">
                    <template
                      v-for="category in assetCategories"
                      :key="category.key"
                    >
                      <!-- Category Row -->
                      <tr
                        class="category-row expandable-row"
                        @click="toggleCategoryExpanded('asset', category.key)"
                      >
                        <td class="pl-10">
                          <v-icon size="small">
                            {{
                              expandedCategories[`asset_${category.key}`]
                                ? "mdi-chevron-up"
                                : "mdi-chevron-down"
                            }}
                          </v-icon>
                        </td>
                        <td class="pl-6 text-grey">{{ category.name }}</td>
                        <template
                          v-for="year in years"
                          :key="`asset-cat-${category.key}-${year}`"
                        >
                          <td
                            colspan="2"
                            class="text-right text-grey year-border-left"
                          >
                            {{
                              formatCurrency(
                                getCategoryTotal("asset", category.key, year)
                              )
                            }}
                          </td>
                        </template>
                        <td></td>
                      </tr>

                      <!-- Category Items (Fourth Level) -->
                      <template
                        v-if="expandedCategories[`asset_${category.key}`]"
                      >
                        <tr
                          v-for="(item, index) in assets[category.key]"
                          :key="`asset-${category.key}-${index}`"
                          class="item-row"
                        >
                          <td colspan="2" class="name-cell">
                            <v-text-field
                              v-model="item.name"
                              variant="underlined"
                              density="compact"
                              hide-details
                              placeholder="Item name"
                              class="name-input"
                            ></v-text-field>
                          </td>
                          <template
                            v-for="year in years"
                            :key="`asset-item-${category.key}-${index}-${year}`"
                          >
                            <td colspan="2" class="text-right year-border-left">
                              <v-text-field
                                v-model.number="item[year]"
                                variant="underlined"
                                density="compact"
                                hide-details
                                type="number"
                                prefix="$"
                                class="item-input value-input"
                              ></v-text-field>
                            </td>
                          </template>
                          <td class="actions-cell">
                            <v-icon
                              size="small"
                              color="success"
                              class="mr-2 action-icon"
                              :loading="item.saving"
                              @click="saveItem('asset', category.key, index)"
                            >
                              mdi-check
                            </v-icon>
                            <v-icon
                              size="small"
                              color="error"
                              class="action-icon"
                              @click="archiveItem('asset', category.key, index)"
                            >
                              mdi-delete
                            </v-icon>
                          </td>
                        </tr>

                        <!-- Add New Item Row -->
                        <tr class="add-item-row">
                          <td :colspan="2 + years.length * 2 + 1" class="pl-4">
                            <v-btn
                              variant="text"
                              size="small"
                              color="primary"
                              prepend-icon="mdi-plus"
                              @click="addNewRow('asset', category.key)"
                            >
                              Add {{ category.name }}
                            </v-btn>
                          </td>
                        </tr>
                      </template>
                    </template>
                  </template>

                  <!-- Liabilities Row (Second Level) -->
                  <tr
                    class="liabilities-row expandable-row"
                    @click="toggleLiabilitiesExpanded"
                  >
                    <td class="pl-6">
                      <v-icon>
                        {{
                          liabilitiesExpanded
                            ? "mdi-chevron-up"
                            : "mdi-chevron-down"
                        }}
                      </v-icon>
                    </td>
                    <td class="pl-4">Liabilities</td>
                    <template
                      v-for="year in years"
                      :key="`liabilities-${year}`"
                    >
                      <td class="text-right year-border-left">
                        {{ formatCurrency(getLiquidLiabilities(year)) }}
                      </td>
                      <td class="text-right">
                        {{ formatCurrency(getTotalLiabilities(year)) }}
                      </td>
                    </template>
                    <td></td>
                  </tr>

                  <!-- Liability Categories (Third Level) -->
                  <template v-if="liabilitiesExpanded">
                    <template
                      v-for="category in liabilityCategories"
                      :key="category.key"
                    >
                      <!-- Category Row -->
                      <tr
                        class="category-row expandable-row"
                        @click="
                          toggleCategoryExpanded('liability', category.key)
                        "
                      >
                        <td class="pl-10">
                          <v-icon size="small">
                            {{
                              expandedCategories[`liability_${category.key}`]
                                ? "mdi-chevron-up"
                                : "mdi-chevron-down"
                            }}
                          </v-icon>
                        </td>
                        <td class="pl-6 text-grey">{{ category.name }}</td>
                        <template
                          v-for="year in years"
                          :key="`liability-cat-${category.key}-${year}`"
                        >
                          <td
                            colspan="2"
                            class="text-right text-grey year-border-left"
                          >
                            {{
                              formatCurrency(
                                getCategoryTotal(
                                  "liability",
                                  category.key,
                                  year
                                )
                              )
                            }}
                          </td>
                        </template>
                        <td></td>
                      </tr>

                      <!-- Category Items (Fourth Level) -->
                      <template
                        v-if="expandedCategories[`liability_${category.key}`]"
                      >
                        <tr
                          v-for="(item, index) in liabilities[category.key]"
                          :key="`liability-${category.key}-${index}`"
                          class="item-row"
                        >
                          <td colspan="2" class="name-cell">
                            <v-text-field
                              v-model="item.name"
                              variant="underlined"
                              density="compact"
                              hide-details
                              placeholder="Item name"
                              class="name-input"
                            ></v-text-field>
                          </td>
                          <template
                            v-for="year in years"
                            :key="`liability-item-${category.key}-${index}-${year}`"
                          >
                            <td colspan="2" class="text-right year-border-left">
                              <v-text-field
                                v-model.number="item[year]"
                                variant="underlined"
                                density="compact"
                                hide-details
                                type="number"
                                prefix="$"
                                class="item-input value-input"
                              ></v-text-field>
                            </td>
                          </template>
                          <td class="actions-cell">
                            <v-icon
                              size="small"
                              color="success"
                              class="mr-2 action-icon"
                              :loading="item.saving"
                              @click="
                                saveItem('liability', category.key, index)
                              "
                            >
                              mdi-check
                            </v-icon>
                            <v-icon
                              size="small"
                              color="error"
                              class="action-icon"
                              @click="
                                archiveItem('liability', category.key, index)
                              "
                            >
                              mdi-delete
                            </v-icon>
                          </td>
                        </tr>

                        <!-- Add New Item Row -->
                        <tr class="add-item-row">
                          <td :colspan="2 + years.length * 2 + 1" class="pl-4">
                            <v-btn
                              variant="text"
                              size="small"
                              color="primary"
                              prepend-icon="mdi-plus"
                              @click="addNewRow('liability', category.key)"
                            >
                              Add {{ category.name }}
                            </v-btn>
                          </td>
                        </tr>
                      </template>
                    </template>
                  </template>
                </template>
              </tbody>
            </v-table>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>

    <!-- Snackbar for notifications -->
    <v-snackbar v-model="snackbar.show" :color="snackbar.color" :timeout="3000">
      {{ snackbar.message }}
    </v-snackbar>
  </v-container>
</template>

<script>
import ApiRequests from "@/api/requests";

export default {
  name: "AnnualFinancialStatements",
  data() {
    return {
      loading: false,
      netWorthExpanded: true,
      assetsExpanded: false,
      liabilitiesExpanded: false,
      expandedCategories: {},
      assetCategories: [
        { key: "cash", name: "Cash & Equivalents", isLiquid: true },
        { key: "investments", name: "Investments", isLiquid: true },
        { key: "housing", name: "Housing", isLiquid: false },
        { key: "vehicles", name: "Vehicles", isLiquid: true },
        { key: "other", name: "Other", isLiquid: false },
      ],
      liabilityCategories: [
        { key: "carLoans", name: "Car Loans", isLiquid: true },
        { key: "mortgage", name: "Mortgage", isLiquid: false },
        { key: "otherLoans", name: "Other Loans", isLiquid: true },
      ],
      assets: {
        cash: [],
        investments: [],
        housing: [],
        vehicles: [],
        other: [],
      },
      liabilities: {
        carLoans: [],
        mortgage: [],
        otherLoans: [],
      },
      snackbar: {
        show: false,
        message: "",
        color: "success",
      },
    };
  },
  computed: {
    years() {
      const currentYear = new Date().getFullYear();
      const yearsArray = [];
      for (let i = 4; i >= 0; i--) {
        yearsArray.push(currentYear - i);
      }
      return yearsArray;
    },
  },
  mounted() {
    this.fetchBalanceSheet();
  },
  methods: {
    async fetchBalanceSheet() {
      this.loading = true;
      try {
        const response = await ApiRequests.getBalanceSheet();
        if (response.data) {
          // Merge API data with local structure
          if (response.data.assets) {
            Object.keys(response.data.assets).forEach((key) => {
              if (this.assets[key] !== undefined) {
                this.assets[key] = this.sortItemsByName(
                  response.data.assets[key]
                );
              }
            });
          }
          if (response.data.liabilities) {
            Object.keys(response.data.liabilities).forEach((key) => {
              if (this.liabilities[key] !== undefined) {
                this.liabilities[key] = this.sortItemsByName(
                  response.data.liabilities[key]
                );
              }
            });
          }
        }
      } catch (error) {
        console.error("Failed to fetch balance sheet:", error);
        this.showSnackbar("Failed to load balance sheet data", "error");
      } finally {
        this.loading = false;
      }
    },
    sortItemsByName(items) {
      return [...items].sort((a, b) => {
        const nameA = (a.name || "").toLowerCase();
        const nameB = (b.name || "").toLowerCase();
        return nameB.localeCompare(nameA);
      });
    },
    toggleNetWorthExpanded() {
      this.netWorthExpanded = !this.netWorthExpanded;
    },
    toggleAssetsExpanded() {
      this.assetsExpanded = !this.assetsExpanded;
    },
    toggleLiabilitiesExpanded() {
      this.liabilitiesExpanded = !this.liabilitiesExpanded;
    },
    toggleCategoryExpanded(type, categoryKey) {
      const key = `${type}_${categoryKey}`;
      this.expandedCategories[key] = !this.expandedCategories[key];
    },
    getCategoryTotal(type, categoryKey, year) {
      const items =
        type === "asset"
          ? this.assets[categoryKey]
          : this.liabilities[categoryKey];
      if (!items) return 0;
      return items.reduce((sum, item) => sum + (item[year] || 0), 0);
    },
    getLiquidAssets(year) {
      return this.assetCategories
        .filter((category) => category.isLiquid)
        .reduce((sum, category) => {
          return sum + this.getCategoryTotal("asset", category.key, year);
        }, 0);
    },
    getTotalAssets(year) {
      return this.assetCategories.reduce((sum, category) => {
        return sum + this.getCategoryTotal("asset", category.key, year);
      }, 0);
    },
    getLiquidLiabilities(year) {
      return this.liabilityCategories
        .filter((category) => category.isLiquid)
        .reduce((sum, category) => {
          return sum + this.getCategoryTotal("liability", category.key, year);
        }, 0);
    },
    getTotalLiabilities(year) {
      return this.liabilityCategories.reduce((sum, category) => {
        return sum + this.getCategoryTotal("liability", category.key, year);
      }, 0);
    },
    getLiquidNetWorth(year) {
      return this.getLiquidAssets(year) - this.getLiquidLiabilities(year);
    },
    getTotalNetWorth(year) {
      return this.getTotalAssets(year) - this.getTotalLiabilities(year);
    },
    formatCurrency(value) {
      if (value === null || value === undefined) return "-";
      return new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
        minimumFractionDigits: 0,
        maximumFractionDigits: 0,
      }).format(value);
    },
    buildAnnualData(item) {
      const annualData = [];
      this.years.forEach((year) => {
        const value = item[year] || 0;
        annualData.push({ [year]: value });
      });
      return annualData;
    },
    addNewRow(type, categoryKey) {
      const newItem = {
        item_id: null,
        name: "",
      };
      this.years.forEach((year) => {
        newItem[year] = 0;
      });

      if (type === "asset") {
        this.assets[categoryKey].push(newItem);
      } else {
        this.liabilities[categoryKey].push(newItem);
      }
    },
    async saveItem(type, categoryKey, index) {
      const items =
        type === "asset"
          ? this.assets[categoryKey]
          : this.liabilities[categoryKey];
      const item = items[index];

      if (!item.name || item.name.trim() === "") {
        this.showSnackbar("Please enter a name for the item", "warning");
        return;
      }

      const apiType = type === "asset" ? "assets" : "liabilities";
      const payload = {
        type: apiType,
        category: categoryKey,
        name: item.name,
        annual_data: this.buildAnnualData(item),
      };

      try {
        if (item.item_id) {
          // Update existing item
          const response = await ApiRequests.updateBalanceSheetItem(
            item.item_id,
            payload
          );
          if (response.data && !response.data.error) {
            this.showSnackbar("Item updated successfully", "success");
            // Re-sort after update
            if (type === "asset") {
              this.assets[categoryKey] = this.sortItemsByName(
                this.assets[categoryKey]
              );
            } else {
              this.liabilities[categoryKey] = this.sortItemsByName(
                this.liabilities[categoryKey]
              );
            }
          } else {
            this.showSnackbar(
              response.data.error || "Failed to update item",
              "error"
            );
          }
        } else {
          // Create new item
          const response = await ApiRequests.createBalanceSheetItem(payload);
          if (response.data && response.data.item_id) {
            item.item_id = response.data.item_id;
            this.showSnackbar("Item created successfully", "success");
            // Re-sort after creation
            if (type === "asset") {
              this.assets[categoryKey] = this.sortItemsByName(
                this.assets[categoryKey]
              );
            } else {
              this.liabilities[categoryKey] = this.sortItemsByName(
                this.liabilities[categoryKey]
              );
            }
          } else {
            this.showSnackbar("Failed to create item", "error");
          }
        }
      } catch (error) {
        console.error("Failed to save item:", error);
        this.showSnackbar("Failed to save item", "error");
      }
    },
    async archiveItem(type, categoryKey, index) {
      const items =
        type === "asset"
          ? this.assets[categoryKey]
          : this.liabilities[categoryKey];
      const item = items[index];

      if (item.item_id) {
        // Archive in database
        try {
          const response = await ApiRequests.archiveBalanceSheetItem(
            item.item_id
          );
          if (response.data && !response.data.error) {
            items.splice(index, 1);
            this.showSnackbar("Item archived successfully", "success");
          } else {
            this.showSnackbar(
              response.data.error || "Failed to archive item",
              "error"
            );
          }
        } catch (error) {
          console.error("Failed to archive item:", error);
          this.showSnackbar("Failed to archive item", "error");
        }
      } else {
        // Just remove from local array (not saved yet)
        items.splice(index, 1);
      }
    },
    showSnackbar(message, color = "success") {
      this.snackbar.message = message;
      this.snackbar.color = color;
      this.snackbar.show = true;
    },
  },
};
</script>

<style scoped>
.balance-sheet-table {
  width: 100%;
  border-collapse: collapse;
}
.year-header {
  border-bottom: 1px solid rgba(255, 255, 255, 0.2);
  border-left: 1px solid rgba(255, 255, 255, 0.3);
}
.sub-header {
  font-size: 0.75rem;
  font-weight: normal;
  color: rgba(255, 255, 255, 0.6);
}
.sub-header:nth-child(odd) {
  border-left: 1px solid rgba(255, 255, 255, 0.3);
}
.year-border-left {
  border-left: 1px solid rgba(255, 255, 255, 0.3);
}
.net-worth-row {
  background-color: rgba(255, 255, 255, 0.1);
}
.assets-row {
  background-color: rgba(85, 239, 196, 0.1);
}
.liabilities-row {
  background-color: rgba(255, 118, 117, 0.1);
}
.category-row {
  background-color: rgba(255, 255, 255, 0.03);
}
.item-row {
  background-color: rgba(255, 255, 255, 0.01);
}
.add-item-row {
  background-color: transparent;
}
.expandable-row {
  cursor: pointer;
}
.expandable-row:hover {
  background-color: rgba(255, 255, 255, 0.15);
}
.name-cell {
  padding-left: 8px !important;
}
.name-input {
  width: 100%;
  max-width: 100%;
}
.item-input {
  max-width: 150px;
}
.value-input {
  max-width: 120px;
  margin-left: auto;
}
.actions-cell {
  white-space: nowrap;
}
.action-icon {
  cursor: pointer;
}
.action-icon:hover {
  opacity: 0.8;
}
</style>
