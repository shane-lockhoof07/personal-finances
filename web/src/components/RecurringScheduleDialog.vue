<template>
  <v-dialog v-model="open" :max-width="isMobile ? '100%' : '720'">
    <v-card>
      <v-card-title class="d-flex align-center">
        <v-icon start>mdi-calendar-sync</v-icon>
        <span>Recurring Transactions</span>
        <v-spacer></v-spacer>
        <v-btn icon variant="text" @click="open = false">
          <v-icon>mdi-close</v-icon>
        </v-btn>
      </v-card-title>

      <v-divider></v-divider>

      <v-card-text>
        <p class="text-caption text-medium-emphasis mb-3">
          These items prefill future months in the schedule. Adjust the
          day-of-month, source, and amount; changes apply to upcoming
          prefilled entries.
        </p>

        <div v-if="loading" class="d-flex justify-center py-6">
          <v-progress-circular indeterminate color="primary"></v-progress-circular>
        </div>

        <v-table v-else density="compact">
          <thead>
            <tr>
              <th class="text-left" style="width: 110px">Day</th>
              <th class="text-left">Source</th>
              <th class="text-left" style="width: 160px">Amount</th>
              <th class="text-right" style="width: 64px">Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, index) in rows" :key="row.id ?? `new-${index}`">
              <td>
                <v-text-field
                  v-model.number="row.day"
                  type="number"
                  min="1"
                  max="31"
                  variant="outlined"
                  density="compact"
                  hide-details
                ></v-text-field>
              </td>
              <td>
                <v-text-field
                  v-model="row.source"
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
                No recurring transactions yet.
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
          Add Recurring Transaction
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

export default {
  name: "RecurringScheduleDialog",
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
      // ids present when the dialog opened, used to detect deletions
      originalIds: [],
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
        const response = await ApiRequests.getRecurringDefaults();
        this.rows = (response.data || []).map((r) => ({ ...r }));
        this.originalIds = this.rows.map((r) => r.id);
      } catch (error) {
        this.notify("Failed to load recurring transactions", "error");
        console.error("Failed to load recurring defaults:", error);
      } finally {
        this.loading = false;
      }
    },

    addRow() {
      this.rows.push({ id: null, day: 1, source: "", amount: 0 });
    },

    async removeRow(row, index) {
      // Unsaved (no id) rows are just dropped locally.
      if (row.id == null) {
        this.rows.splice(index, 1);
        return;
      }
      this.savingId = row.id;
      try {
        await ApiRequests.deleteRecurringDefault(row.id);
        this.rows.splice(index, 1);
        this.originalIds = this.originalIds.filter((id) => id !== row.id);
        this.$emit("saved");
      } catch (error) {
        this.notify("Failed to delete row", "error");
        console.error("Failed to delete recurring default:", error);
      } finally {
        this.savingId = null;
      }
    },

    valid(row) {
      return (
        row.source &&
        String(row.source).trim().length > 0 &&
        Number.isFinite(Number(row.day)) &&
        Number(row.day) >= 1 &&
        Number(row.day) <= 31 &&
        Number.isFinite(Number(row.amount))
      );
    },

    async saveAll() {
      const invalid = this.rows.some((r) => !this.valid(r));
      if (invalid) {
        this.notify("Each row needs a source, a day 1-31, and a numeric amount", "error");
        return;
      }

      this.saving = true;
      try {
        for (const row of this.rows) {
          const payload = {
            day: Number(row.day),
            source: String(row.source).trim(),
            amount: Number(row.amount),
          };
          if (row.id == null) {
            await ApiRequests.addRecurringDefault(payload);
          } else {
            await ApiRequests.updateRecurringDefault({ id: row.id, ...payload });
          }
        }
        this.notify("Recurring transactions saved", "success");
        this.$emit("saved");
        this.open = false;
      } catch (error) {
        this.notify("Failed to save changes", "error");
        console.error("Failed to save recurring defaults:", error);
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
