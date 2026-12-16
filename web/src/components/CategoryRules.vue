<template>
  <v-container fluid>
    <v-row justify="center">
      <v-col cols="12" lg="10">
        <!-- Learned from how people categorized -->
        <v-card v-if="canEdit" rounded="lg" class="mb-4">
          <v-card-title class="d-flex align-center flex-wrap ga-2">
            <v-icon>mdi-lightbulb-on-outline</v-icon>
            <span>Suggested rules</span>
            <v-chip v-if="suggestions.length" size="small" color="primary" variant="tonal">
              {{ suggestions.length }}
            </v-chip>
            <v-spacer></v-spacer>
            <v-btn v-if="suggestions.length > 1" variant="tonal" size="small" prepend-icon="mdi-check-all"
                   :loading="busy === 'all'" :disabled="!!busy" @click="acceptAll">
              Create all {{ suggestions.length }}
            </v-btn>
          </v-card-title>
          <v-card-subtitle class="wrap pb-2">
            Learned from your own categorizing: each vendor below was given the same category at
            least three times.
          </v-card-subtitle>
          <v-card-text class="pt-2">
            <div v-if="loadingSuggestions" class="py-2">
              <v-progress-linear indeterminate color="primary"></v-progress-linear>
            </div>
            <div v-else-if="!suggestions.length" class="text-body-2 text-medium-emphasis">
              Nothing to suggest right now. Suggestions appear once you have categorized a vendor
              the same way a few times.
            </div>
            <div v-else>
              <div v-for="(s, i) in suggestions" :key="`${s.pattern}|${s.category}`"
                   class="rule-row rule-row--suggestion" :class="{ 'rule-row--first': i === 0 }">
                <div class="rule-text">
                  <div class="text-body-1">
                    Vendor {{ matchWords(s.match_type) }} <strong>“{{ s.pattern }}”</strong>
                    <v-icon size="small" class="mx-1">mdi-arrow-right</v-icon>
                    <strong>{{ s.category }}</strong>
                  </div>
                  <div class="text-body-2 text-medium-emphasis">
                    Categorized this way {{ s.support }} of {{ s.total }} times<span v-if="s.examples.length">
                    · e.g. {{ s.examples.join(", ") }}</span>
                  </div>
                  <div v-if="s.uncategorized" class="text-body-2 text-primary">
                    Would categorize {{ plural(s.uncategorized, "waiting transaction") }}
                  </div>
                </div>
                <div class="rule-actions">
                  <v-btn color="primary" variant="flat" size="small" :loading="busy === key(s)"
                         :disabled="!!busy && busy !== key(s)" @click="accept(s)">Create rule</v-btn>
                  <v-btn variant="text" size="small" @click="editSuggestion(s)">Edit first</v-btn>
                  <v-btn variant="text" size="small" :disabled="busy === key(s)" @click="dismiss(s)">
                    Dismiss
                  </v-btn>
                </div>
              </div>
            </div>
          </v-card-text>
        </v-card>

        <!-- The rules -->
        <v-card rounded="lg">
          <v-card-title class="d-flex align-center flex-wrap ga-2">
            <v-icon>mdi-flash-auto</v-icon>
            <span>Rules</span>
            <v-spacer></v-spacer>
            <template v-if="canEdit">
              <v-btn variant="tonal" size="small" prepend-icon="mdi-play" :loading="applying"
                     :disabled="!rules.length" @click="applyAll">Run now</v-btn>
              <v-btn color="primary" variant="flat" size="small" prepend-icon="mdi-plus" @click="newRule()">
                New rule
              </v-btn>
            </template>
          </v-card-title>
          <v-card-subtitle class="wrap pb-2">
            Rules categorize new transactions as they arrive. When several match, the most specific
            wins: an exact match, then the longest text, then a rule with an amount or card.
          </v-card-subtitle>
          <v-card-text class="pt-2">
            <div v-if="loadingRules" class="py-2">
              <v-progress-linear indeterminate color="primary"></v-progress-linear>
            </div>
            <div v-else-if="!rules.length" class="text-body-2 text-medium-emphasis">
              No rules yet.<span v-if="canEdit"> Create one, or accept a suggestion above.</span>
            </div>
            <div v-else>
              <div v-for="(r, i) in rules" :key="r.id" class="rule-row" :class="{ 'rule-row--first': i === 0 }">
                <v-switch :model-value="r.enabled" :disabled="!canEdit || busy === r.id" color="primary"
                          density="compact" hide-details class="rule-switch flex-grow-0"
                          :aria-label="r.enabled ? 'Turn rule off' : 'Turn rule on'"
                          @update:model-value="(v) => toggle(r, v)"></v-switch>
                <div class="rule-text" :class="{ 'text-disabled': !r.enabled }">
                  <div class="text-body-1">
                    Vendor {{ matchWords(r.match_type) }} <strong>“{{ r.pattern }}”</strong>
                    <v-icon size="small" class="mx-1">mdi-arrow-right</v-icon>
                    <strong>{{ r.category }}</strong>
                  </div>
                  <div class="text-body-2 text-medium-emphasis">
                    <span v-if="conditions(r)">Only {{ conditions(r) }} · </span>
                    {{ usage(r) }}
                    <span v-if="r.origin === 'suggested'"> · from a suggestion</span>
                  </div>
                  <div v-if="oftenCorrected(r)" class="text-body-2 text-warning">
                    <v-icon size="small">mdi-alert-outline</v-icon>
                    Changed by hand {{ plural(r.times_corrected, "time") }}: check it is still right.
                  </div>
                </div>
                <div v-if="canEdit" class="rule-actions rule-actions--icons">
                  <v-btn icon variant="text" size="small" aria-label="Edit rule" @click="editRule(r)">
                    <v-icon>mdi-pencil</v-icon>
                  </v-btn>
                  <v-btn icon variant="text" size="small" aria-label="Delete rule" @click="confirmDelete = r">
                    <v-icon>mdi-delete-outline</v-icon>
                  </v-btn>
                </div>
              </div>
            </div>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>

    <CategoryRuleDialog v-model="dialog" :rule="dialogRule" :categories="categories" :card-families="cardFamilies"
                        @saved="onSaved" />

    <v-dialog :model-value="!!confirmDelete" max-width="420" @update:model-value="(v) => !v && (confirmDelete = null)">
      <v-card v-if="confirmDelete">
        <v-card-title>Delete this rule?</v-card-title>
        <v-card-text>
          Vendor {{ matchWords(confirmDelete.match_type) }} “{{ confirmDelete.pattern }}” →
          {{ confirmDelete.category }}. Transactions it already categorized keep their category.
        </v-card-text>
        <v-card-actions>
          <v-spacer></v-spacer>
          <v-btn variant="text" @click="confirmDelete = null">Cancel</v-btn>
          <v-btn color="error" variant="flat" :loading="busy === confirmDelete.id" @click="remove(confirmDelete)">
            Delete
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </v-container>
</template>

<script>
import ApiRequests from "@/api/requests";
import CategoryRuleDialog from "@/components/CategoryRuleDialog.vue";
import { amountRange, formatCard, matchWords } from "@/composables/categoryRules";

const RULE_FIELDS = ["match_type", "pattern", "category", "min_amount", "max_amount", "card_family"];

export default {
  name: "CategoryRules",
  components: { CategoryRuleDialog },
  props: {
    categories: { type: Array, default: () => [] },
    cardFamilies: { type: Array, default: () => [] },
    canEdit: { type: Boolean, default: false },
  },
  // categorized: transactions were categorized (the waiting list changed).
  // suggestions: the number of suggested rules, for the tab's badge.
  // notify: a message for the page's snackbar.
  emits: ["categorized", "suggestions", "notify"],
  data() {
    return {
      rules: [],
      suggestions: [],
      loadingRules: false,
      loadingSuggestions: false,
      applying: false,
      busy: null,
      dialog: false,
      dialogRule: null,
      confirmDelete: null,
    };
  },
  mounted() {
    this.refresh();
  },
  methods: {
    matchWords,
    key(s) {
      return `${s.pattern}|${s.category}`;
    },
    plural(n, word) {
      return `${n} ${word}${n === 1 ? "" : "s"}`;
    },
    conditions(r) {
      return [amountRange(r), r.card_family ? `on ${formatCard(r.card_family)}` : ""].filter(Boolean).join(", ");
    },
    usage(r) {
      if (!r.times_applied) return "Not used yet";
      return `Categorized ${this.plural(r.times_applied, "transaction")}`;
    },
    // Corrected at least twice, and in at least one of five uses.
    oftenCorrected(r) {
      return r.times_corrected >= 2 && r.times_corrected * 5 >= r.times_applied;
    },
    refresh() {
      return Promise.all([this.loadRules(), this.loadSuggestions()]);
    },
    async loadRules() {
      this.loadingRules = !this.rules.length;
      try {
        const { data } = await ApiRequests.getRules();
        this.rules = data.rules || [];
      } catch {
        this.$emit("notify", "Could not load the rules.", "error");
      } finally {
        this.loadingRules = false;
      }
    },
    async loadSuggestions() {
      if (!this.canEdit) return;
      this.loadingSuggestions = !this.suggestions.length;
      try {
        const { data } = await ApiRequests.getRuleSuggestions();
        this.suggestions = data.suggestions || [];
        this.$emit("suggestions", this.suggestions.length);
      } catch {
        this.suggestions = [];
      } finally {
        this.loadingSuggestions = false;
      }
    },
    newRule(prefill = {}) {
      this.dialogRule = { ...prefill };
      this.dialog = true;
    },
    editRule(r) {
      this.dialogRule = { ...r };
      this.dialog = true;
    },
    editSuggestion(s) {
      this.newRule({ match_type: s.match_type, pattern: s.pattern, category: s.category, origin: "suggested" });
    },
    reportSaved(data, verb) {
      const parts = [];
      if (data.applied) parts.push(`categorized ${this.plural(data.applied, "transaction")}`);
      if (data.recategorized) parts.push(`changed ${data.recategorized}`);
      this.$emit("notify", `Rule ${verb}${parts.length ? `: ${parts.join(", ")}` : ""}.`);
      if (data.applied || data.recategorized) this.$emit("categorized");
    },
    async onSaved(data) {
      this.reportSaved(data, this.dialogRule && this.dialogRule.id ? "saved" : "created");
      await this.refresh();
    },
    async accept(s) {
      this.busy = this.key(s);
      try {
        const { data } = await ApiRequests.createRule({
          match_type: s.match_type, pattern: s.pattern, category: s.category, origin: "suggested",
          apply_uncategorized: true,
        });
        this.reportSaved(data, "created");
        await this.refresh();
      } catch {
        this.$emit("notify", "Could not create the rule.", "error");
      } finally {
        this.busy = null;
      }
    },
    // Every suggestion as a rule, one after another.
    async acceptAll() {
      this.busy = "all";
      let created = 0;
      let applied = 0;
      try {
        for (const s of this.suggestions) {
          const { data } = await ApiRequests.createRule({
            match_type: s.match_type, pattern: s.pattern, category: s.category, origin: "suggested",
            apply_uncategorized: true,
          });
          created += 1;
          applied += data.applied || 0;
        }
      } catch {
        this.$emit("notify", "Some rules could not be created.", "error");
      } finally {
        this.busy = null;
      }
      if (created) {
        this.$emit("notify", `Created ${this.plural(created, "rule")}` +
          (applied ? `: categorized ${this.plural(applied, "transaction")}.` : "."));
      }
      if (applied) this.$emit("categorized");
      await this.refresh();
    },
    async dismiss(s) {
      this.busy = this.key(s);
      try {
        await ApiRequests.dismissRuleSuggestion(s);
        this.suggestions = this.suggestions.filter((x) => this.key(x) !== this.key(s));
        this.$emit("suggestions", this.suggestions.length);
      } catch {
        this.$emit("notify", "Could not dismiss the suggestion.", "error");
      } finally {
        this.busy = null;
      }
    },
    async toggle(r, enabled) {
      this.busy = r.id;
      try {
        const body = Object.fromEntries(RULE_FIELDS.map((k) => [k, r[k]]));
        // Turning a rule back on also categorizes what it matches that is waiting.
        const { data } = await ApiRequests.updateRule(r.id, { ...body, enabled, apply_uncategorized: enabled });
        Object.assign(r, data.rule);
        if (data.applied) this.reportSaved(data, "turned on");
      } catch {
        this.$emit("notify", "Could not change the rule.", "error");
      } finally {
        this.busy = null;
      }
    },
    async remove(r) {
      this.busy = r.id;
      try {
        await ApiRequests.deleteRule(r.id);
        this.confirmDelete = null;
        this.$emit("notify", "Rule deleted.");
        await this.refresh();
      } catch {
        this.$emit("notify", "Could not delete the rule.", "error");
      } finally {
        this.busy = null;
      }
    },
    async applyAll() {
      this.applying = true;
      try {
        const { data } = await ApiRequests.applyRules();
        this.$emit("notify", data.applied
          ? `Categorized ${this.plural(data.applied, "transaction")}.`
          : "No waiting transactions matched a rule.");
        if (data.applied) this.$emit("categorized");
        await this.refresh();
      } catch {
        this.$emit("notify", "Could not run the rules.", "error");
      } finally {
        this.applying = false;
      }
    },
  },
};
</script>

<style scoped>
.wrap {
  white-space: normal;
}

.rule-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 0;
  border-top: thin solid rgba(var(--v-border-color), var(--v-border-opacity));
}

.rule-row--first {
  border-top: none;
  padding-top: 0;
}

.rule-text {
  flex: 1 1 auto;
  min-width: 0;
  overflow-wrap: anywhere;
}

.rule-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  flex: 0 0 auto;
}

.rule-switch {
  flex: 0 0 auto;
}

/* A phone: a suggestion's buttons go under its text. A rule keeps its
   switch and icons beside the text. */
@media (max-width: 599px) {
  .rule-row--suggestion {
    flex-wrap: wrap;
  }

  .rule-row--suggestion .rule-actions {
    flex-basis: 100%;
  }

  .rule-row {
    align-items: flex-start;
  }

  .rule-actions--icons {
    flex-direction: column;
  }
}
</style>
