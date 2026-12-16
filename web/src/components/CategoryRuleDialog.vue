<template>
  <v-dialog v-model="open" :max-width="isMobile ? '100%' : '640'" :fullscreen="isMobile" scrollable>
    <v-card>
      <v-card-title class="d-flex align-center">
        <v-icon start>mdi-flash-auto</v-icon>
        <span>{{ isEdit ? "Edit rule" : "New rule" }}</span>
        <v-spacer></v-spacer>
        <v-btn icon variant="text" aria-label="Close" @click="open = false">
          <v-icon>mdi-close</v-icon>
        </v-btn>
      </v-card-title>

      <v-divider></v-divider>

      <v-card-text>
        <p class="text-body-2 text-medium-emphasis mb-4">
          Transactions whose vendor matches are categorized as they arrive. Case and
          punctuation are ignored.
        </p>

        <v-row dense>
          <v-col cols="12" sm="4">
            <v-select v-model="form.match_type" :items="matchTypes" label="Vendor" variant="outlined"
                      density="comfortable" hide-details></v-select>
          </v-col>
          <v-col cols="12" sm="8">
            <v-text-field v-model="form.pattern" label="Text" placeholder="corner cafe" variant="outlined"
                          density="comfortable" hide-details autofocus></v-text-field>
          </v-col>
          <v-col cols="12">
            <v-autocomplete v-model="form.category" :items="categories" label="Category" variant="outlined"
                            density="comfortable" hide-details></v-autocomplete>
          </v-col>
        </v-row>

        <v-expansion-panels v-model="conditionsPanel" variant="accordion" class="mt-3">
          <v-expansion-panel value="conditions">
            <v-expansion-panel-title>
              Only when&hellip;
              <span v-if="conditionsSummary" class="text-medium-emphasis ml-2">{{ conditionsSummary }}</span>
            </v-expansion-panel-title>
            <v-expansion-panel-text>
              <v-row dense>
                <v-col cols="6" sm="4">
                  <v-text-field v-model="form.min_amount" label="Amount from" prefix="$" inputmode="decimal"
                                variant="outlined" density="comfortable" hide-details clearable></v-text-field>
                </v-col>
                <v-col cols="6" sm="4">
                  <v-text-field v-model="form.max_amount" label="Amount to" prefix="$" inputmode="decimal"
                                variant="outlined" density="comfortable" hide-details clearable></v-text-field>
                </v-col>
                <v-col cols="12" sm="4">
                  <v-select v-model="form.card_family" :items="cardItems" label="Card" variant="outlined"
                            density="comfortable" hide-details clearable></v-select>
                </v-col>
              </v-row>
            </v-expansion-panel-text>
          </v-expansion-panel>
        </v-expansion-panels>

        <v-switch v-if="isEdit" v-model="form.enabled" label="Enabled" color="primary" hide-details
                  class="mt-2"></v-switch>

        <!-- What it would match -->
        <div class="mt-4">
          <div class="text-subtitle-2 mb-1">Matches</div>
          <div v-if="!patternOk" class="text-body-2 text-medium-emphasis">
            Type at least two letters or digits.
          </div>
          <div v-else-if="previewing && !preview" class="py-2">
            <v-progress-linear indeterminate color="primary"></v-progress-linear>
          </div>
          <template v-else-if="preview">
            <div class="text-body-2 mb-2">
              {{ matchSummary }}
            </div>
            <v-checkbox v-if="preview.uncategorized && form.enabled" v-model="form.apply_uncategorized"
                        density="compact" hide-details color="primary"
                        :label="`Categorize the ${plural(preview.uncategorized, 'waiting transaction')} now`">
            </v-checkbox>
            <v-checkbox v-if="preview.different && form.category && form.enabled" v-model="form.recategorize" density="compact"
                        hide-details color="primary"
                        :label="`Also change ${plural(preview.different, 'transaction')} now in ${differentList} to ${form.category}`">
            </v-checkbox>
            <div v-if="preview.examples.length" class="mt-2 examples">
              <div v-for="(t, i) in preview.examples" :key="i" class="example">
                <div class="d-flex ga-3">
                  <span class="vendor text-body-2">{{ t.vendor }}</span>
                  <span class="text-body-2 text-no-wrap ml-auto">{{ money(t.amount) }}</span>
                </div>
                <div class="text-caption">
                  <span class="text-medium-emphasis">{{ t.date }} · </span>
                  <span :class="exampleClass(t)">{{ t.category || "uncategorized" }}</span>
                </div>
              </div>
            </div>
          </template>
        </div>

        <v-alert v-if="error" type="error" variant="tonal" density="compact" class="mt-3">{{ error }}</v-alert>
      </v-card-text>

      <v-divider></v-divider>

      <v-card-actions>
        <v-spacer></v-spacer>
        <v-btn variant="text" @click="open = false">Cancel</v-btn>
        <v-btn color="primary" variant="flat" :loading="saving" :disabled="!canSave" @click="save">
          {{ isEdit ? "Save" : "Create rule" }}
        </v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script>
import ApiRequests from "@/api/requests";
import { useBreakpoints } from "@/composables/useBreakpoints";
import { MATCH_TYPES, amountRange, formatCard, normalizeVendor } from "@/composables/categoryRules";

function blank() {
  return {
    match_type: "starts_with",
    pattern: "",
    category: null,
    min_amount: null,
    max_amount: null,
    card_family: null,
    enabled: true,
    origin: "user",
    apply_uncategorized: true,
    recategorize: false,
  };
}

function amountOrNull(value) {
  if (value === null || value === undefined || String(value).trim() === "") return null;
  const n = Number(String(value).replace(/[$,\s]/g, ""));
  return Number.isFinite(n) ? n : NaN;
}

export default {
  name: "CategoryRuleDialog",
  props: {
    modelValue: { type: Boolean, default: false },
    // Starting values; with an id, the rule is edited.
    rule: { type: Object, default: null },
    categories: { type: Array, default: () => [] },
    cardFamilies: { type: Array, default: () => [] },
  },
  emits: ["update:modelValue", "saved"],
  setup() {
    const { isMobile } = useBreakpoints();
    return { isMobile };
  },
  data() {
    return {
      form: blank(),
      matchTypes: MATCH_TYPES,
      conditionsPanel: null,
      preview: null,
      previewing: false,
      previewTimer: null,
      previewSeq: 0,
      saving: false,
      error: "",
    };
  },
  computed: {
    open: {
      get() {
        return this.modelValue;
      },
      set(v) {
        this.$emit("update:modelValue", v);
      },
    },
    isEdit() {
      return !!(this.rule && this.rule.id);
    },
    cardItems() {
      return this.cardFamilies.map((value) => ({ value, title: formatCard(value) }));
    },
    patternOk() {
      return normalizeVendor(this.form.pattern).length >= 2;
    },
    amountsOk() {
      const min = amountOrNull(this.form.min_amount);
      const max = amountOrNull(this.form.max_amount);
      if (Number.isNaN(min) || Number.isNaN(max)) return false;
      return min === null || max === null || min <= max;
    },
    canSave() {
      return this.patternOk && this.amountsOk && !!this.form.category && !this.saving;
    },
    conditionsSummary() {
      const parts = [];
      const range = this.amountsOk
        ? amountRange({ min_amount: amountOrNull(this.form.min_amount), max_amount: amountOrNull(this.form.max_amount) })
        : "";
      if (range) parts.push(range);
      if (this.form.card_family) parts.push(formatCard(this.form.card_family));
      return parts.join(", ");
    },
    differentList() {
      const entries = Object.entries(this.preview?.different_categories || {});
      return entries.map(([c, n]) => (entries.length > 1 ? `${c} (${n})` : c)).join(", ");
    },
    matchSummary() {
      const p = this.preview;
      const total = p.uncategorized + p.same + p.different;
      if (!total) return "Nothing yet. It will categorize matching transactions when they arrive.";
      const parts = [];
      if (p.uncategorized) parts.push(`${p.uncategorized} waiting to be categorized`);
      if (!this.form.category) {
        if (p.same + p.different) parts.push(`${p.same + p.different} already categorized`);
      } else {
        if (p.same) parts.push(`${p.same} already ${this.form.category}`);
        if (p.different) parts.push(`${p.different} in other categories`);
      }
      return `${this.plural(total, "transaction")}: ${parts.join(", ")}.`;
    },
    // What the preview depends on.
    previewKey() {
      return JSON.stringify([
        this.form.match_type, normalizeVendor(this.form.pattern), this.form.category,
        this.form.min_amount, this.form.max_amount, this.form.card_family,
      ]);
    },
  },
  watch: {
    modelValue: {
      immediate: true,
      handler(v) {
        if (v) this.reset();
      },
    },
    previewKey() {
      if (this.open) this.schedulePreview();
    },
  },
  beforeUnmount() {
    clearTimeout(this.previewTimer);
  },
  methods: {
    reset() {
      const r = this.rule || {};
      this.form = {
        ...blank(),
        ...Object.fromEntries(Object.entries(r).filter(([k]) => k in blank())),
      };
      this.conditionsPanel =
        r.min_amount != null || r.max_amount != null || r.card_family ? "conditions" : null;
      this.preview = null;
      this.error = "";
      this.schedulePreview(0);
    },
    money(value) {
      if (value === null || value === undefined) return "";
      return Number(value).toLocaleString(undefined, { style: "currency", currency: "USD" });
    },
    plural(n, word) {
      return `${n} ${word}${n === 1 ? "" : "s"}`;
    },
    exampleClass(t) {
      if (!t.category) return "text-primary";
      return !this.form.category || t.category === this.form.category ? "text-medium-emphasis" : "text-warning";
    },
    payload() {
      return {
        match_type: this.form.match_type,
        pattern: this.form.pattern,
        category: this.form.category || "",
        min_amount: amountOrNull(this.form.min_amount),
        max_amount: amountOrNull(this.form.max_amount),
        card_family: this.form.card_family || null,
      };
    },
    schedulePreview(delay = 300) {
      clearTimeout(this.previewTimer);
      if (!this.patternOk || !this.amountsOk) {
        this.preview = null;
        return;
      }
      this.previewTimer = setTimeout(this.loadPreview, delay);
    },
    async loadPreview() {
      const seq = ++this.previewSeq;
      this.previewing = true;
      try {
        // The preview does not need a category; any valid name will do.
        const body = { ...this.payload(), category: this.form.category || "-" };
        const { data } = await ApiRequests.previewRule(body);
        if (seq === this.previewSeq) this.preview = data;
      } catch {
        if (seq === this.previewSeq) this.preview = null;
      } finally {
        if (seq === this.previewSeq) this.previewing = false;
      }
    },
    async save() {
      this.saving = true;
      this.error = "";
      const body = {
        ...this.payload(),
        apply_uncategorized: this.form.enabled && this.form.apply_uncategorized,
        recategorize: this.form.enabled && this.form.recategorize && !!this.preview?.different,
      };
      try {
        const { data } = this.isEdit
          ? await ApiRequests.updateRule(this.rule.id, { ...body, enabled: this.form.enabled })
          : await ApiRequests.createRule({ ...body, origin: this.form.origin });
        this.$emit("saved", data);
        this.open = false;
      } catch (e) {
        const status = e.response?.status;
        this.error =
          status === 409 ? "That rule already exists." :
          status === 422 ? "Check the text, category and amounts." :
          "Could not save the rule. Please try again.";
      } finally {
        this.saving = false;
      }
    },
  },
};
</script>

<style scoped>
.example {
  padding: 6px 0;
  border-top: thin solid rgba(var(--v-border-color), var(--v-border-opacity));
}

.example .vendor {
  min-width: 0;
  overflow-wrap: anywhere;
}
</style>
