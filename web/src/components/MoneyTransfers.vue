<template>
  <v-progress-linear
    :active="loading"
    :indeterminate="loading"
    color="#FFFFFF"
  ></v-progress-linear>
  <v-container fluid>
    <!-- Add Transfer Card -->
    <v-card elevation="16" class="mb-4">
      <v-card-title class="d-flex align-center">
        <span>Add Money Transfer</span>
        <v-btn
          icon="mdi-information-outline"
          variant="text"
          size="small"
          class="ml-2"
          @click="infoDialog = true"
        ></v-btn>
        <v-spacer></v-spacer>
        <v-tooltip text="Edit transfer presets" location="top">
          <template v-slot:activator="{ props }">
            <v-btn
              v-bind="props"
              icon="mdi-pencil"
              size="small"
              variant="text"
              @click="openPresetDialog(transferPresetKeys, 'Edit Money Transfer Defaults')"
            ></v-btn>
          </template>
        </v-tooltip>
      </v-card-title>
      <v-card-text>
        <v-form
          ref="transferForm"
          @submit.prevent="addMoneyTransfer"
          :disabled="loading"
        >
          <v-row align="center">
            <v-col cols="12" sm="6" md="2">
              <v-text-field
                label="Amount"
                v-model="transfer"
                type="number"
                prefix="$"
                variant="outlined"
                :rules="[
                  (v) => !!v || 'Amount is required',
                  (v) => v != 0 || 'Amount cannot be zero',
                ]"
                density="comfortable"
                :disabled="loading"
              >
              </v-text-field>
            </v-col>
            <v-col cols="12" sm="6" md="2">
              <v-autocomplete
                label="Month"
                v-model="month"
                :items="months"
                variant="outlined"
                :rules="[(v) => !!v || 'Month is required']"
                density="comfortable"
                :disabled="loading"
              >
              </v-autocomplete>
            </v-col>
            <v-col cols="12" sm="6" md="2">
              <v-autocomplete
                label="Year"
                v-model="addYear"
                :items="years"
                variant="outlined"
                :rules="[(v) => !!v || 'Year is required']"
                density="comfortable"
                :disabled="loading"
              >
              </v-autocomplete>
            </v-col>
            <v-col cols="12" sm="6" md="2">
              <v-autocomplete
                label="Type"
                v-model="type"
                :items="types"
                variant="outlined"
                :rules="[(v) => !!v || 'Type is required']"
                density="comfortable"
                :disabled="loading"
              >
              </v-autocomplete>
            </v-col>
            <v-col cols="12" sm="6" md="2">
              <v-text-field
                label="Description"
                v-model="description"
                variant="outlined"
                :rules="[(v) => !!v || 'Description is required']"
                density="comfortable"
                :disabled="loading"
              >
              </v-text-field>
            </v-col>
            <v-col cols="12" sm="6" md="2">
              <v-btn
                block
                size="x-large"
                rounded="lg"
                color="primary"
                type="submit"
                :loading="loading"
                :disabled="!isFormValid || loading"
              >
                Add
              </v-btn>
            </v-col>
          </v-row>
        </v-form>
      </v-card-text>
    </v-card>

    <!-- Transfers List Card -->
    <v-card elevation="16">
      <v-card-title class="d-flex flex-wrap align-center ga-2 pb-3">
        <span>Money Transfers for {{ selectedMonth }} {{ selectedYear }}</span>
        <v-chip size="small" variant="tonal">
          {{ netMode === 'inflow' ? 'Net Inflow' : 'Net Outflow' }}
        </v-chip>
      </v-card-title>
      <v-card-text>
        <v-row>
          <v-col cols="12" sm="6" md="4">
            <v-autocomplete
              label="Month"
              :model-value="selectedMonth"
              @update:model-value="$emit('update:selected-month', $event)"
              :items="months"
              density="comfortable"
              variant="outlined"
              :disabled="loading"
            >
            </v-autocomplete>
          </v-col>
          <v-col cols="12" sm="6" md="4">
            <v-autocomplete
              label="Year"
              :model-value="selectedYear"
              @update:model-value="$emit('update:selected-year', $event)"
              :items="years"
              density="comfortable"
              variant="outlined"
              :disabled="loading"
            >
            </v-autocomplete>
          </v-col>
        </v-row>
        <v-row>
          <v-col cols="12">
            <v-table density="comfortable">
              <thead>
                <tr>
                  <th class="text-left">Amount</th>
                  <th class="text-left">Month</th>
                  <th class="text-left">Type</th>
                  <th class="text-left">Description</th>
                  <th class="text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                <tr v-if="!hasTransfers">
                  <td colspan="5" class="text-center">
                    No transfers available for this period
                  </td>
                </tr>
                <tr
                  v-else
                  v-for="(item, index) in currentMonthTransfers"
                  :key="index"
                >
                  <td>{{ formatCurrency(displayAmount(item.amount)) }}</td>
                  <td>{{ item.month }}</td>
                  <td>
                    <v-chip
                      :color="getTypeColor(item.type)"
                      size="small"
                      text-color="white"
                    >
                      {{ item.type }}
                    </v-chip>
                  </td>
                  <td>{{ item.description }}</td>
                  <td class="text-right">
                    <v-btn
                      icon="mdi-pencil"
                      size="small"
                      variant="text"
                      @click="editItem(item, index)"
                      :disabled="loading"
                    ></v-btn>
                    <v-btn
                      icon="mdi-delete"
                      size="small"
                      variant="text"
                      color="error"
                      @click="deleteItemConfirm(item, index)"
                      :disabled="loading"
                    ></v-btn>
                  </td>
                </tr>
              </tbody>
            </v-table>
          </v-col>
        </v-row>
        <v-row v-if="hasTransfers" class="mt-4">
          <v-col cols="12" sm="4" align="center">
            <div class="text-subtitle-1">Total Transfers</div>
            <div class="text-h5">{{ formatCurrency(displayAmount(totalAmount)) }}</div>
          </v-col>
          <v-col cols="12" sm="4" align="center">
            <div class="text-subtitle-1">Number of Transfers</div>
            <div class="text-h5">{{ currentMonthTransfers.length }}</div>
          </v-col>
          <v-col cols="12" sm="4" align="center">
            <div class="text-subtitle-1">Average Transfer</div>
            <div class="text-h5">{{ formatCurrency(displayAmount(averageAmount)) }}</div>
          </v-col>
        </v-row>
      </v-card-text>
    </v-card>

    <!-- Edit Dialog -->
    <v-dialog v-model="editDialog" max-width="500px">
      <v-card elevation="16">
        <v-card-title>Edit Transfer</v-card-title>
        <v-card-text>
          <v-text-field
            label="Amount"
            v-model="editedItem.amount"
            type="number"
            prefix="$"
            variant="outlined"
            density="comfortable"
            :rules="[
              (v) => !!v || 'Amount is required',
              (v) => v != 0 || 'Amount cannot be zero',
            ]"
          ></v-text-field>
          <v-autocomplete
            label="Month"
            v-model="editedItem.month"
            :items="months"
            variant="outlined"
            density="comfortable"
          ></v-autocomplete>
          <v-autocomplete
            label="Year"
            v-model="editedItem.year"
            :items="years"
            variant="outlined"
            density="comfortable"
          ></v-autocomplete>
          <v-autocomplete
            label="Type"
            v-model="editedItem.type"
            :items="types"
            variant="outlined"
            density="comfortable"
          ></v-autocomplete>
          <v-text-field
            label="Description"
            v-model="editedItem.description"
            variant="outlined"
            density="comfortable"
          ></v-text-field>
        </v-card-text>
        <v-card-actions>
          <v-spacer></v-spacer>
          <v-btn variant="text" @click="editDialog = false">Cancel</v-btn>
          <v-btn
            color="primary"
            variant="text"
            @click="saveEdit"
            :disabled="loading"
          >
            Save
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Delete Confirmation Dialog -->
    <v-dialog v-model="confirmDialog" max-width="400px">
      <v-card elevation="16">
        <v-card-title>Confirm Delete</v-card-title>
        <v-card-text>
          Are you sure you want to delete this transfer?
        </v-card-text>
        <v-card-actions>
          <v-spacer></v-spacer>
          <v-btn variant="text" @click="confirmDialog = false">Cancel</v-btn>
          <v-btn
            color="error"
            variant="text"
            @click="confirmDelete"
            :disabled="loading"
          >
            Delete
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Info Dialog -->
    <v-dialog v-model="infoDialog" max-width="600px">
      <v-card elevation="16">
        <v-card-title>How to Use Money Transfers</v-card-title>
        <v-card-text>
          <div class="text-body-1">
            <p class="mb-3">
              <strong>Adding Transfers:</strong>
            </p>
            <ul class="mb-4">
              <li>Enter a <strong>positive amount</strong> (e.g., $100) for money you are sending out</li>
              <li>Enter a <strong>negative amount</strong> (e.g., -$50) for money you are receiving back</li>
              <li>Select the month, year, and transfer type (Venmo, PayPal, Cash, or Other)</li>
              <li>Add a description to help you remember what the transfer was for</li>
            </ul>

            <p class="mb-3">
              <strong>Viewing Transfers:</strong>
            </p>
            <ul class="mb-4">
              <li>Use the month and year dropdowns in the "Money Transfers" section to filter transfers</li>
              <li>The table shows all transfers for the selected period</li>
              <li>View summary statistics including total, count, and average transfers</li>
            </ul>

            <p class="mb-3">
              <strong>Managing Transfers:</strong>
            </p>
            <ul>
              <li>Click the <v-icon size="small">mdi-pencil</v-icon> icon to edit an existing transfer</li>
              <li>Click the <v-icon size="small" color="error">mdi-delete</v-icon> icon to delete a transfer</li>
            </ul>
          </div>
        </v-card-text>
        <v-card-actions>
          <v-spacer></v-spacer>
          <v-btn color="primary" variant="text" @click="infoDialog = false">
            Got it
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
  </v-container>
</template>

<script>
import ApiRequests from "@/api/requests";
import PresetEditDialog from "@/components/PresetEditDialog.vue";

export default {
  name: "MoneyTransfers",
  components: {
    PresetEditDialog,
  },
  props: {
    selectedMonth: {
      type: String,
      required: true,
    },
    selectedYear: {
      type: String,
      required: true,
    },
    months: {
      type: Array,
      required: true,
    },
    years: {
      type: Array,
      required: true,
    },
  },
  emits: ["update:selected-month", "update:selected-year"],
  data() {
    return {
      loading: false,
      description: "",
      moneyTransfers: {},
      month: null,
      addYear: new Date().getFullYear().toString(),
      transfer: null,
      type: null,
      types: ["Venmo", "PayPal", "Cash", "Other"],
      typeColors: {
        Venmo: "#3D95CE",
        PayPal: "#169BD7",
        Cash: "#21A038",
        Other: "#757575",
      },
      editDialog: false,
      confirmDialog: false,
      infoDialog: false,
      editedItem: {
        id: null,
        amount: null,
        month: "",
        year: "",
        type: "",
        description: "",
      },
      editedIndex: -1,
      deleteItem: null,
      deleteIndex: -1,
      snackbar: false,
      snackbarColor: "error",
      snackbarText: "",

      // 'outflow' (default): positive = outflow, negative = inflow.
      // 'inflow': flip the displayed sign (display only — stored values unchanged).
      netMode: "outflow",

      // PresetEditDialog state
      presetDialog: false,
      presetDialogKeys: [],
      presetDialogTitle: "",
    };
  },

  computed: {
    transferPresetKeys() {
      return ['moneyTransfers.types', 'moneyTransfers.netMode'];
    },
    currentMonthTransfers() {
      if (
        !this.moneyTransfers ||
        !this.moneyTransfers[this.selectedYear] ||
        !this.moneyTransfers[this.selectedYear][this.selectedMonth]
      ) {
        return [];
      }
      return this.moneyTransfers[this.selectedYear][this.selectedMonth];
    },

    hasTransfers() {
      return (
        this.currentMonthTransfers && this.currentMonthTransfers.length > 0
      );
    },

    totalAmount() {
      if (!this.hasTransfers) return 0;
      return this.currentMonthTransfers.reduce(
        (sum, item) => sum + Number(item.amount),
        0
      );
    },

    averageAmount() {
      if (!this.hasTransfers) return 0;
      return this.totalAmount / this.currentMonthTransfers.length;
    },

    typeBreakdown() {
      if (!this.hasTransfers) return {};

      const breakdown = {};
      this.currentMonthTransfers.forEach((item) => {
        breakdown[item.type] = (breakdown[item.type] || 0) + 1;
      });

      return breakdown;
    },

    isFormValid() {
      return (
        this.transfer &&
        this.month &&
        this.addYear &&
        this.type &&
        this.description
      );
    },
  },

  async created() {
    this.month = this.months[new Date().getMonth()];
    await this.loadPresets();
  },

  mounted() {
    if (Object.keys(this.moneyTransfers).length < 1) {
      this.loading = true;
      this.getMoneyTransfers();
    }
  },

  methods: {
    async loadPresets() {
      // Seed the type list and net mode from saved settings; fall back to
      // the literals in data() if the request fails.
      try {
        const response = await ApiRequests.getSettings();
        const v = response.data?.values || {};
        if (Array.isArray(v['moneyTransfers.types']) && v['moneyTransfers.types'].length) {
          this.types = v['moneyTransfers.types'];
        }
        if (v['moneyTransfers.netMode']) this.netMode = v['moneyTransfers.netMode'];
      } catch (e) {
        console.error("Failed to load transfer presets:", e);
      }
    },

    openPresetDialog(keys, title) {
      this.presetDialogKeys = keys;
      this.presetDialogTitle = title;
      this.presetDialog = true;
    },

    async onPresetsSaved(updated) {
      if (Array.isArray(updated['moneyTransfers.types']) && updated['moneyTransfers.types'].length) {
        this.types = updated['moneyTransfers.types'];
      }
      if (updated['moneyTransfers.netMode']) this.netMode = updated['moneyTransfers.netMode'];
      // Re-sync from the source of truth so the chip always reflects the persisted
      // value, even if the emitted diff omitted a key or carried a stale baseline.
      await this.loadPresets();
    },

    // Sign-translation display layer. Stored convention: positive = outflow.
    // In 'inflow' mode we flip the displayed sign only.
    displayAmount(amount) {
      const n = Number(amount) || 0;
      return this.netMode === 'inflow' ? -n : n;
    },

    async getMoneyTransfers() {
      try {
        this.loading = true;
        const response = await ApiRequests.getMoneyTransfers();
        this.moneyTransfers = response.data;
      } catch (e) {
        console.error("Failed to fetch money transfers:", e);
        this.showError("Failed to load money transfers. Please try again.");
      } finally {
        this.loading = false;
      }
    },

    async addMoneyTransfer() {
      if (!this.isFormValid) return;

      try {
        this.loading = true;
        const data = {
          amount: this.transfer,
          month: this.month,
          year: this.addYear,
          type: this.type,
          description: this.description,
        };

        const response = await ApiRequests.addMoneyTransfer(data);
        this.moneyTransfers = response.data;

        // Update view to show newly added transfer
        this.$emit("update:selected-month", this.month);
        this.$emit("update:selected-year", this.addYear);

        // Reset only the value fields; keep type and the chosen month so the
        // user can log several similar transfers in a row without re-selecting.
        this.description = "";
        this.transfer = null;

        if (this.$refs.transferForm) {
          this.$refs.transferForm.resetValidation();
        }
      } catch (e) {
        console.error("Failed to add money transfer:", e);
        this.showError("Failed to add money transfer. Please try again.");
      } finally {
        this.loading = false;
      }
    },

    editItem(item, index) {
      this.editedIndex = index;
      this.editedItem = {
        id: item.id,
        amount: item.amount,
        month: item.month,
        year: item.year,
        type: item.type,
        description: item.description,
      };
      this.editDialog = true;
    },

    async saveEdit() {
      try {
        this.loading = true;
        const response = await ApiRequests.updateMoneyTransfer(this.editedItem);
        this.moneyTransfers = response.data;

        // Update selected view if the year changed
        this.$emit("update:selected-month", this.editedItem.month);
        this.$emit("update:selected-year", this.editedItem.year);

        this.editDialog = false;
      } catch (e) {
        console.error("Failed to update money transfer:", e);
        this.showError("Failed to update money transfer. Please try again.");
      } finally {
        this.loading = false;
      }
    },

    deleteItemConfirm(item, index) {
      this.deleteItem = item;
      this.deleteIndex = index;
      this.confirmDialog = true;
    },

    async confirmDelete() {
      try {
        this.loading = true;
        const response = await ApiRequests.deleteMoneyTransfer(
          this.deleteItem.id
        );
        this.moneyTransfers = response.data;

        this.confirmDialog = false;
        this.deleteItem = null;
        this.deleteIndex = -1;
      } catch (e) {
        console.error("Failed to delete money transfer:", e);
        this.showError("Failed to delete money transfer. Please try again.");
      } finally {
        this.loading = false;
      }
    },

    getTypeColor(type) {
      return this.typeColors[type] || "#757575";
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
