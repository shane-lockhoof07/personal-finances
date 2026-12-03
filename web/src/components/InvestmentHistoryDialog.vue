<template>
  <v-dialog v-model="open" :max-width="isMobile ? '100%' : '640'">
    <v-card>
      <v-card-title class="d-flex align-center">
        <v-icon start>mdi-chart-line-variant</v-icon>
        <span>Investment Amounts</span>
        <v-spacer></v-spacer>
        <v-btn icon variant="text" @click="open = false">
          <v-icon>mdi-close</v-icon>
        </v-btn>
      </v-card-title>

      <v-divider></v-divider>

      <v-card-text>
        <p class="text-caption text-medium-emphasis mb-3">
          The monthly investment amount used in the financial overview. Each
          entry applies from its effective month until the next change. To change
          the amount going forward, add a new entry; to correct the past, edit an
          existing one.
        </p>

        <div v-if="loading" class="d-flex justify-center py-6">
          <v-progress-circular indeterminate color="primary"></v-progress-circular>
        </div>

        <v-table v-else density="compact">
          <thead>
            <tr>
              <th class="text-left" style="width: 130px">Effective Month</th>
              <th class="text-left" style="width: 110px">Year</th>
              <th class="text-left">Amount</th>
              <th class="text-right" style="width: 64px">Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, index) in rows" :key="row.id ?? `new-${index}`">
              <td>
                <v-select
                  v-model.number="row.start_month"
                  :items="monthOptions"
                  item-title="title"
                  item-value="value"
                  variant="outlined"
                  density="compact"
                  hide-details
                ></v-select>
              </td>
              <td>
                <v-text-field
                  v-model.number="row.start_year"
                  type="number"
                  variant="outlined"
                  density="compact"
                  hide-details
                ></v-text-field>
              </td>
              <td>
                <v-text-field
                  v-model.number="row.amount"
                  type="number"
                  prefix="$"
                  variant="outlined"
                  density="compact"
                  hide-details
                ></v-text-field>
              </td>
              <td class="text-right">
                <v-btn
                  icon="mdi-delete"
                  size="small"
                  variant="text"
                  color="error"
                  :loading="savingId === row.id"
                  @click="removeRow(row, index)"
                ></v-btn>
              </td>
            </tr>
            <tr v-if="rows.length === 0">
              <td colspan="4" class="text-center text-medium-emphasis">
                No investment amounts set yet.
              </td>
            </tr>
          </tbody>
        </v-table>

        <v-btn
          class="mt-3"
          variant="text"
          prepend-icon="mdi-plus"
          @click="addRow"
        >
          Add Investment Change
        </v-btn>
      </v-card-text>

      <v-divider></v-divider>

      <v-card-actions>
        <v-spacer></v-spacer>
        <v-btn variant="text" :disabled="saving" @click="open = false">Cancel</v-btn>
        <v-btn
          color="primary"
          variant="flat"
          :loading="saving"
          :disabled="loading"
          @click="saveAll"
        >
          Save Changes
        </v-btn>
      </v-card-actions>
    </v-card>

    <v-snackbar v-model="snackbar.show" :color="snackbar.color" :timeout="3000">
      {{ snackbar.text }}
    </v-snackbar>
  </v-dialog>
</template>

<script>
import ApiRequests from "@/api/requests";
import { useBreakpoints } from "@/composables/useBreakpoints";

const MONTH_NAMES = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

export default {
  name: "InvestmentHistoryDialog",
  props: {
    modelValue: { type: Boolean, default: false },
  },
  emits: ["update:modelValue", "saved"],
  setup() {
    const { isMobile } = useBreakpoints();
    return { isMobile };
  },
  data() {
    return {
      loading: false,
      saving: false,
      savingId: null,
      rows: [],
      snackbar: { show: false, text: "", color: "success" },
    };
  },
  computed: {
    open: {
      get() {
        return this.modelValue;
      },
      set(value) {
        this.$emit("update:modelValue", value);
      },
    },
    monthOptions() {
      return MONTH_NAMES.map((name, i) => ({ title: name, value: i + 1 }));
    },
  },
  watch: {
    modelValue(isOpen) {
      if (isOpen) this.load();
    },
  },
  methods: {
    async load() {
      this.loading = true;
      try {
        const response = await ApiRequests.getInvestmentHistory();
        this.rows = (response.data || []).map((r) => ({ ...r }));
      } catch (error) {
        this.notify("Failed to load investment amounts", "error");
        console.error("Failed to load investment history:", error);
      } finally {
        this.loading = false;
      }
    },

    addRow() {
      // Default a new change to the current month/year so the common case
      // (set a new amount starting now) needs only the amount filled in.
      const now = new Date();
      this.rows.push({
        id: null,
        start_year: now.getFullYear(),
        start_month: now.getMonth() + 1,
        amount: 0,
      });
    },

    async removeRow(row, index) {
      // Unsaved (no id) rows are just dropped locally.
      if (row.id == null) {
        this.rows.splice(index, 1);
        return;
      }
      this.savingId = row.id;
      try {
        await ApiRequests.deleteInvestment(row.id);
        this.rows.splice(index, 1);
        this.$emit("saved");
      } catch (error) {
        this.notify("Failed to delete entry", "error");
        console.error("Failed to delete investment entry:", error);
      } finally {
        this.savingId = null;
      }
    },

    valid(row) {
      return (
        Number.isFinite(Number(row.start_year)) &&
        Number(row.start_year) > 0 &&
        Number.isInteger(Number(row.start_month)) &&
        Number(row.start_month) >= 1 &&
        Number(row.start_month) <= 12 &&
        Number.isFinite(Number(row.amount))
      );
    },

    async saveAll() {
      const invalid = this.rows.some((r) => !this.valid(r));
      if (invalid) {
        this.notify("Each entry needs a month, a year, and a numeric amount", "error");
        return;
      }

      // Two entries with the same effective month would collide on save.
      const seen = new Set();
      for (const r of this.rows) {
        const key = `${r.start_year}-${r.start_month}`;
        if (seen.has(key)) {
          this.notify("Two entries share the same effective month", "error");
          return;
        }
        seen.add(key);
      }

      this.saving = true;
      try {
        for (const row of this.rows) {
          const payload = {
            start_year: Number(row.start_year),
            start_month: Number(row.start_month),
            amount: Number(row.amount),
          };
          if (row.id == null) {
            await ApiRequests.addInvestment(payload);
          } else {
            await ApiRequests.updateInvestment({ id: row.id, ...payload });
          }
        }
        this.notify("Investment amounts saved", "success");
        this.$emit("saved");
        this.open = false;
      } catch (error) {
        this.notify("Failed to save changes", "error");
        console.error("Failed to save investment history:", error);
      } finally {
        this.saving = false;
      }
    },

    notify(text, color = "success") {
      this.snackbar = { show: true, text, color };
    },
  },
};
</script>
