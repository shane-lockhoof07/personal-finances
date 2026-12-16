<template>
  <v-tabs v-model="tab" bg-color="#ccccccff" height="56">
    <v-tab value="new">Categorize New</v-tab>
    <v-tab value="categorized">Categorized</v-tab>
    <v-tab value="rules">
      Rules
      <v-badge v-if="ruleSuggestionCount" :content="ruleSuggestionCount" color="primary" inline
               :aria-label="`${ruleSuggestionCount} suggested rules`"></v-badge>
    </v-tab>
    <v-tab v-if="canEdit" value="upload">Upload Transactions</v-tab>
  </v-tabs>
  <v-window v-model="tab" :touch="false">
    <v-window-item value="new">
    <v-row v-if="error">
        <v-col>
            <v-alert
                dense
                type="error"
                border="left"
            >
                {{ error }}
                <div class="mt-2">
                    <v-btn small @click="refreshTransactions">Try Again</v-btn>
                </div>
            </v-alert>
        </v-col>
    </v-row>
    <v-container fluid v-if="canEdit">
        <!-- Two equal buttons side by side on a phone (they wrapped onto
             uneven rows of their own), their usual size on wider screens. -->
        <div class="tool-buttons">
            <v-btn variant="tonal" prepend-icon="mdi-auto-fix" :loading="suggesting"
                   :size="isMobile ? 'small' : 'default'" @click="suggest">
                {{ isMobile ? 'Suggest' : 'Suggest categories' }}
            </v-btn>
            <v-btn variant="tonal" prepend-icon="mdi-folder-sync-outline" :loading="scanning"
                   :size="isMobile ? 'small' : 'default'" @click="scan">
                {{ isMobile ? 'Scan imports' : 'Scan imports folder' }}
            </v-btn>
            <span v-if="suggestNote" class="text-caption text-medium-emphasis suggest-note">{{ suggestNote }}</span>
        </div>
    </v-container>
    <v-container fluid v-if="newTransactions">
        <v-row v-if="loadingTransactions">
            <v-col class="text-center">
                <v-progress-circular
                    indeterminate
                    color="primary"
                    size="64"
                ></v-progress-circular>
                <div class="mt-3">Loading transactions...</div>
            </v-col>
        </v-row>
        <v-row>
            <v-col cols="12" class="pb-0">
                Please categorize the following transaction:
            </v-col>
        </v-row>
        <v-row justify="center">
            <v-col cols="12" md="10" lg="10">
                <v-card rounded="lg" elevation="16">
                    <v-card-text>
                        <!-- Mobile: Card-based layout -->
                        <div v-if="currentTransaction && isMobile" class="transaction-card-mobile">
                            <v-row>
                                <v-col cols="12">
                                    <div class="text-subtitle-2 text-grey">Vendor</div>
                                    <div class="text-h6 mb-3">{{ currentTransaction.vendor }}</div>
                                </v-col>
                                <v-col cols="6">
                                    <div class="text-subtitle-2 text-grey">Date</div>
                                    <div class="text-body-1">{{ formatDate(currentTransaction.date) }}</div>
                                </v-col>
                                <v-col cols="6">
                                    <div class="text-subtitle-2 text-grey">Card</div>
                                    <div class="text-body-1">{{ formatCardIssuer(currentTransaction.card_issuer, currentTransaction.card_family) }}</div>
                                </v-col>
                                <v-col cols="12">
                                    <div class="text-subtitle-2 text-grey">Amount</div>
                                    <div class="text-h5 text-primary">${{ currentTransaction.amount }}</div>
                                </v-col>
                            </v-row>
                        </div>

                        <!-- Desktop: Table layout -->
                        <v-table v-else-if="currentTransaction">
                            <thead>
                                <tr>
                                    <th class="text-center">Date</th>
                                    <th class="text-center">Vendor</th>
                                    <th class="text-center">Amount</th>
                                    <th class="text-center">Card</th>
                                </tr>
                            </thead>
                            <tbody>
                                <tr>
                                    <td class="text-center">{{ formatDate(currentTransaction.date) }}</td>
                                    <td class="text-center">{{ currentTransaction.vendor }}</td>
                                    <td class="text-center">$ {{ currentTransaction.amount }}</td>
                                    <td class="text-center">{{ formatCardIssuer(currentTransaction.card_issuer, currentTransaction.card_family) }}</td>
                                </tr>
                            </tbody>
                        </v-table>
                    </v-card-text>
                </v-card>
            </v-col>
        </v-row>
        <v-row v-if="bestSuggestion" justify="center" class="mb-2">
            <v-col cols="12" md="10" lg="10" class="text-center">
                <span class="text-medium-emphasis mr-2">Suggested:</span>
                <v-btn
                    color="primary"
                    variant="flat"
                    rounded="xl"
                    size="large"
                    prepend-icon="mdi-check"
                    :disabled="!canEdit"
                    @click="updateCategory(bestSuggestion.category)"
                >
                    {{ bestSuggestion.category }}
                </v-btn>
                <div class="text-caption text-medium-emphasis mt-1">
                    {{ suggestionLabel(bestSuggestion) }}
                </div>
            </v-col>
        </v-row>
        <v-row class="cat-row">
            <!-- Three to a row on a phone: one per row put most categories
                 several screens below the transaction. -->
            <v-col v-for="category in orderedCategories"
                   :key="category"
                   cols="4"
                   md="3"
                   class="cat-col">
                <v-btn
                    :size="isMobile ? 'default' : 'x-large'"
                    rounded="xl"
                    block
                    :class="{ 'text-capitalize cat-btn-phone': isMobile }"
                    :min-height="isMobile ? '48px' : undefined"
                    :disabled="!canEdit"
                    @click="updateCategory(category)"
                >
                    {{ category }}
                </v-btn>
            </v-col>
        </v-row>
        <v-row v-if="canEdit && currentTransaction" justify="center">
            <v-col cols="12" class="text-center">
                <v-btn variant="text" prepend-icon="mdi-flash-auto" @click="ruleForCurrent">
                    Make a rule for this vendor
                </v-btn>
            </v-col>
        </v-row>
    </v-container>
    <v-container fluid v-if="redoTransactions && !newTransactions">
        <v-row>
            <v-col cols="12" class="pb-0">
                The following transaction could not be parsed, please fill out the relevant information for this transaction.
            </v-col>
        </v-row>
        <v-row justify="center">
            <v-col cols="12" md="10" lg="10">
                <v-card rounded="lg" elevation="16">
                    <v-card-text v-if="currentTransaction">
                        <v-row justify="center">
                            <v-table>
                                <tbody>
                                    <tr>
                                        <td v-for="(item, idx) in currentTransaction" :key="idx" class="text-body-1 text-md-h5">{{item}}</td>
                                    </tr>
                                </tbody>
                            </v-table>
                        </v-row>
                        <v-row>
                            <v-col cols="6" md="3">
                                <v-text-field
                                    label="Date (DD-MM-YYYY)"
                                    v-model="misformattedDate"
                                ></v-text-field>
                            </v-col>
                            <v-col cols="6" md="3">
                                <v-text-field
                                    label="Amount"
                                    v-model="misformattedAmount"
                                ></v-text-field>
                            </v-col>  
                            <v-col cols="6" md="3">
                                <v-autocomplete
                                    label="Category"
                                    v-model="misformattedCat"
                                    :items="orderedCategories"
                                ></v-autocomplete>
                            </v-col>  
                            <v-col cols="6" md="3">
                                <v-text-field
                                    label="Vendor"
                                    v-model="misformattedVendor"
                                ></v-text-field>
                            </v-col>                        
                        </v-row>
                        <v-row v-if="errorText" justify="center">
                            ERROR!! {{ errorText }}
                        </v-row>
                    </v-card-text>
                    <v-card-actions>
                        <v-btn
                            block
                            @click="addTransaction()"
                        >Add Transaction</v-btn>
                    </v-card-actions>
                </v-card>
            </v-col>
        </v-row>
    </v-container>
    <v-container fluid v-else-if="completedAll">
        <v-row>
            <v-col class="text-center">
                <h3>All transactions have been categorized!</h3>
            </v-col>
        </v-row>
    </v-container>
    <v-btn size="x-large" rounded="xl" block @click="resetTransactions" v-if="newTransactions">Reset</v-btn>
    </v-window-item>

    <v-window-item value="categorized">
      <v-container fluid>
        <v-row>
          <v-col cols="6" md="3">
            <v-autocomplete
              label="Month"
              v-model="selectedMonth"
              :items="months"
              clearable
            ></v-autocomplete>
          </v-col>
          <v-col cols="6" md="3">
            <v-autocomplete
              label="Year"
              v-model="selectedYear"
              :items="years"
              clearable
            ></v-autocomplete>
          </v-col>
          <v-col cols="6" md="3">
            <v-autocomplete
              label="Card Family"
              v-model="selectedCardFamily"
              :items="cardFamilyOptions"
              clearable
            ></v-autocomplete>
          </v-col>
          <v-col cols="6" md="3">
            <v-autocomplete
              label="Card Name"
              v-model="selectedCardName"
              :items="cardNameOptions"
              clearable
            ></v-autocomplete>
          </v-col>
        </v-row>
        <v-row justify="center">
          <v-col cols="12">
            <v-card rounded="lg" elevation="16">
              <v-data-table
                :headers="categorizedHeaders"
                :items="filteredCategorizedTransactions"
                :sort-by="[{ key: 'date', order: 'desc' }]"
                :items-per-page="-1"
              >
                <template v-slot:[`item.date`]="{ item }">
                  {{ formatDate(item.date) }}
                </template>
                <template v-slot:[`item.card_issuer`]="{ item }">
                  {{ formatCardIssuer(item.card_issuer, item.card_family) }}
                </template>
                <template v-slot:[`item.amount`]="{ item }">
                  $ {{ item.amount }}
                </template>
                <template v-slot:[`item.category`]="{ item }">
                  <v-select
                    :items="orderedCategories"
                    :model-value="item.category"
                    :prepend-inner-icon="item.category_rule_id ? 'mdi-flash-auto' : undefined"
                    :title="item.category_rule_id ? 'Set by a rule' : undefined"
                    @update:model-value="(val) => saveCategory(item, val)"
                    density="compact"
                    hide-details
                    variant="plain"
                  ></v-select>
                </template>
              </v-data-table>
            </v-card>
          </v-col>
        </v-row>
      </v-container>
    </v-window-item>

    <v-window-item value="rules">
      <CategoryRules
          ref="rules"
          :categories="orderedCategories"
          :card-families="cardFamilies"
          :can-edit="canEdit"
          @categorized="getNewTransactions"
          @suggestions="(n) => (ruleSuggestionCount = n)"
          @notify="showNotification"
      />
    </v-window-item>

    <v-window-item value="upload">
      <v-container fluid>
        <v-row justify="center">
          <v-col cols="12" md="10" lg="8">
            <v-card rounded="lg" elevation="16">
              <v-card-title>Upload a Transaction File</v-card-title>
              <v-card-text>
                <p class="mb-4 text-grey">
                    Drag and drop a transaction CSV below or click to browse. The card
                    type is detected from the file automatically; if it can't tell the
                    exact card apart, pick yours from the list.
                </p>

                <!-- Drag & drop zone -->
                <div
                    class="upload-dropzone"
                    :class="{ 'upload-dropzone--active': dragActive }"
                    @dragover.prevent="dragActive = true"
                    @dragenter.prevent="dragActive = true"
                    @dragleave.prevent="dragActive = false"
                    @drop.prevent="onDrop"
                    @click="$refs.fileInput.click()"
                >
                    <input
                        ref="fileInput"
                        type="file"
                        accept=".csv,.txt"
                        class="d-none"
                        @change="onFileSelected"
                    />
                    <v-icon size="48" color="grey">mdi-cloud-upload-outline</v-icon>
                    <div class="mt-2" v-if="selectedFile">
                        <strong>{{ selectedFile.name }}</strong>
                        ({{ (selectedFile.size / 1024).toFixed(1) }} KB)
                    </div>
                    <div class="mt-2" v-else>
                        Drop a .csv file here, or click to browse
                    </div>
                </div>

                <!-- Optional card selection -->
                <v-row class="mt-4" align="center">
                    <v-col cols="12" sm="9" md="10">
                        <v-autocomplete
                            label="Card (optional — auto-detected if blank)"
                            v-model="selectedCard"
                            :items="cardOptions"
                            clearable
                            hide-details
                        ></v-autocomplete>
                    </v-col>
                    <v-col cols="12" sm="3" md="2" class="text-center">
                        <v-btn
                            variant="text"
                            prepend-icon="mdi-pencil"
                            @click="openPresetDialog(['cards.owned'], 'Edit My Cards Default')"
                        >Edit</v-btn>
                    </v-col>
                </v-row>
              </v-card-text>
              <v-card-actions>
                <v-btn
                    block
                    color="primary"
                    :loading="uploading"
                    :disabled="!selectedFile || uploading"
                    @click="onSaveUpload"
                >Save</v-btn>
              </v-card-actions>
            </v-card>
          </v-col>
        </v-row>
      </v-container>
    </v-window-item>
  </v-window>

  <v-snackbar
      v-model="snackbar.show"
      :color="snackbar.color"
      :timeout="snackbar.timeout"
      bottom
      right
  >
      {{ snackbar.text }}
      <template v-slot:action="{ attrs }">
          <v-btn
              text
              v-bind="attrs"
              @click="snackbar.show = false"
          >
              Close
          </v-btn>
      </template>
  </v-snackbar>

  <CategoryRuleDialog
      v-model="ruleDialog"
      :rule="ruleDialogRule"
      :categories="orderedCategories"
      :card-families="cardFamilies"
      @saved="onRuleSaved"
  />

  <PresetEditDialog
      v-model="presetDialog"
      :preset-keys="presetDialogKeys"
      :title="presetDialogTitle"
      @saved="onPresetsSaved"
  />
</template>

<script>
import ApiRequests from "@/api/requests";
import { useAuth } from "@/composables/useAuth";
import { useBreakpoints } from "@/composables/useBreakpoints";
import PresetEditDialog from "@/components/PresetEditDialog.vue";
import CategoryRules from "@/components/CategoryRules.vue";
import CategoryRuleDialog from "@/components/CategoryRuleDialog.vue";
import { patternFor } from "@/composables/categoryRules";

// Card families a rule can be limited to (scripts/card_family.py), besides
// any the ledger shows.
const KNOWN_CARD_FAMILIES = ["amex", "bilt", "capital_one", "citi", "discover", "wells_fargo"];

// Maps the human-readable card labels (from the cards.owned preset) to the
// canonical card_type the upload endpoint expects.
const CARD_LABEL_TO_TYPE = {
    "Discover": "discover",
    "Capital One Venture": "capone_venture",
    "Capital One Venture X": "capone_venture_x",
    "Citi Custom": "citi_custom",
    "Citi Double": "citi_double",
    "AMEX Blue": "amex_blue",
    "AMEX Delta": "amex_delta",
    "Wells Fargo": "wells_fargo",
    "Bilt": "bilt",
};

export default {
    components: {
        PresetEditDialog,
        CategoryRules,
        CategoryRuleDialog,
    },
    setup() {
        const { isMobile, isDesktop } = useBreakpoints();
        const { canEdit } = useAuth();

        return {
            isMobile,
            isDesktop,
            canEdit,
        };
    },
    data() {
        return {
            suggesting: false,
            scanning: false,
            suggestNote: "",
            tab: 'new',
            // Rules tab
            ruleSuggestionCount: 0,
            ruleDialog: false,
            ruleDialogRule: null,
            // Upload Transactions tab
            selectedFile: null,
            selectedCard: null,
            cardOptions: [],
            uploading: false,
            dragActive: false,
            presetDialog: false,
            presetDialogKeys: [],
            presetDialogTitle: '',
            allCategorizedTransactions: [],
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
            years: [],
            selectedMonth: null,
            selectedYear: new Date().getFullYear().toString(),
            selectedCardFamily: null,
            selectedCardName: null,
            categorizedHeaders: [
                { title: 'Date', key: 'date' },
                { title: 'Source', key: 'card_issuer' },
                { title: 'Vendor', key: 'vendor' },
                { title: 'Amount', key: 'amount' },
                { title: 'Category', key: 'category' },
            ],
            categories: {},
            newTransactions: false,
            redoTransactions: false,
            orderedCategories: [],
            errorText: null,
            uncategorizedTransactions: [],
            loadingTransactions: false,
            error: null,
            misformattedDate: null,
            misformattedAmount: null,
            misformattedCat: null,
            misformattedVendor: null,
            misformattedTransactions: [],
            currentTransactionIndex: 0,
            completedAll: false,
            snackbar: {
                show: false,
                text: '',
                color: 'success',
                timeout: 3000
            },
            tableHeaders: [
                {key: 'date', title: 'Date'}, 
                {key: 'vendor', title: 'Vendor'}, 
                {key: 'amount', title: 'Amount'}, 
                {key: 'card_issuer', title: 'Card'}
            ]
        }
    },

    computed: {
        bestSuggestion() {
            const t = this.newTransactions ? this.currentTransaction : null;
            return (t && t.suggestions && t.suggestions.best) || null;
        },

        currentTransaction() {
            if (this.uncategorizedTransactions.length > this.currentTransactionIndex) {
                return this.uncategorizedTransactions[this.currentTransactionIndex];
            }
            if (this.misformattedTransactions.length > this.currentTransactionIndex) {
                return this.misformattedTransactions[this.currentTransactionIndex];
            }
            return null;
        },

        cardFamilies() {
            const seen = new Set(KNOWN_CARD_FAMILIES);
            [...this.uncategorizedTransactions, ...this.allCategorizedTransactions].forEach(t => {
                if (t && t.card_family) seen.add(t.card_family);
            });
            return [...seen].sort();
        },

        cardFamilyOptions() {
            const seen = new Map();
            this.allCategorizedTransactions.forEach(t => {
                if (t.card_family && !seen.has(t.card_family)) {
                    seen.set(t.card_family, this.formatCardIssuer(t.card_family));
                }
            });
            return Array.from(seen, ([value, title]) => ({ title, value }))
                .sort((a, b) => a.title.localeCompare(b.title));
        },

        cardNameOptions() {
            const seen = new Map();
            this.allCategorizedTransactions.forEach(t => {
                // Respect the selected family so the name list narrows accordingly.
                if (this.selectedCardFamily && t.card_family !== this.selectedCardFamily) return;
                if (t.card_issuer && !seen.has(t.card_issuer)) {
                    seen.set(t.card_issuer, this.formatCardIssuer(t.card_issuer));
                }
            });
            return Array.from(seen, ([value, title]) => ({ title, value }))
                .sort((a, b) => a.title.localeCompare(b.title));
        },

        filteredCategorizedTransactions() {
            return this.allCategorizedTransactions
                .filter(t => t.category && t.category !== '')
                .filter(t => {
                    if (this.selectedMonth) {
                        const monthNumber = this.months.indexOf(this.selectedMonth) + 1;
                        if (Number(t.month) !== monthNumber) return false;
                    }
                    if (this.selectedYear) {
                        if (String(t.year) !== String(this.selectedYear)) return false;
                    }
                    if (this.selectedCardFamily) {
                        if (t.card_family !== this.selectedCardFamily) return false;
                    }
                    if (this.selectedCardName) {
                        if (t.card_issuer !== this.selectedCardName) return false;
                    }
                    return true;
                });
        }
    },

    watch: {
        tab(newTab) {
            if (newTab === 'categorized') {
                this.getAllCategorizedTransactions();
            } else if (newTab === 'rules' && this.$refs.rules) {
                // Categorizing since the last visit can change the suggestions.
                this.$refs.rules.refresh();
            }
        },
        // Clear a selected card name if it no longer belongs to the chosen family.
        selectedCardFamily() {
            if (this.selectedCardName &&
                !this.cardNameOptions.some(o => o.value === this.selectedCardName)) {
                this.selectedCardName = null;
            }
        }
    },

    created() {
        this.initializeYears();
        this.selectedMonth = this.months[new Date().getMonth()];
    },

    mounted() {
        this.sortedCategories();
        this.getNewTransactions();
        this.loadCardPresets();
        this.loadRuleSuggestionCount();
    },

    methods: {
        async loadRuleSuggestionCount() {
            if (!this.canEdit) return;
            try {
                const { data } = await ApiRequests.getRuleSuggestions();
                this.ruleSuggestionCount = (data.suggestions || []).length;
            } catch {
                this.ruleSuggestionCount = 0;
            }
        },

        // "Make a rule for this vendor": the vendor text without store numbers,
        // and the category suggested for it, if any.
        ruleForCurrent() {
            const t = this.currentTransaction;
            if (!t) return;
            this.ruleDialogRule = {
                pattern: patternFor(t.vendor),
                category: this.bestSuggestion ? this.bestSuggestion.category : null,
            };
            this.ruleDialog = true;
        },

        async onRuleSaved(data) {
            const n = data.applied || 0;
            this.showNotification(n
                ? `Rule created: categorized ${n} transaction${n === 1 ? "" : "s"}.`
                : "Rule created.");
            if (n || data.recategorized) await this.getNewTransactions();
            if (this.$refs.rules) this.$refs.rules.refresh();
            this.loadRuleSuggestionCount();
        },

        suggestionLabel(s) {
            const source = { history: "same vendor as before", fast: "fast model", strong: "overnight model" }[s.source] || s.source;
            const confidence = s.confidence != null ? `, ${Math.round(s.confidence * 100)}% sure` : "";
            return `${s.reason && s.source !== "history" ? s.reason + " · " : ""}${source}${confidence}`;
        },

        async suggest() {
            this.suggesting = true;
            try {
                const { data } = await ApiRequests.suggestCategories();
                const parts = [];
                if (data.rules) parts.push(`${data.rules} categorized by rules`);
                parts.push(`${data.history} from history`);
                if (data.model) parts.push(`${data.model} from the model`);
                if (data.error === "over_limit") parts.push("monthly AI limit reached");
                else if (data.error) parts.push(`model unavailable (${data.error})`);
                this.suggestNote = parts.join(", ");
                await this.getNewTransactions();
            } catch (e) {
                this.suggestNote = "Suggestions failed";
            } finally {
                this.suggesting = false;
            }
        },

        async scan() {
            this.scanning = true;
            try {
                const { data } = await ApiRequests.scanImports();
                this.suggestNote = `Scan: ${data.added} new, ${data.misformatted} misformatted`;
                await this.getNewTransactions();
            } catch (e) {
                this.suggestNote = "Scan failed";
            } finally {
                this.scanning = false;
            }
        },

        initializeYears() {
            const currentYear = new Date().getFullYear();
            for (let y = currentYear; y >= 2025; y--) {
                this.years.push(y.toString());
            }
        },

        async getAllCategorizedTransactions() {
            try {
                const response = await ApiRequests.getAllTransactions();
                this.allCategorizedTransactions = response.data.transactions || [];
            } catch (e) {
                console.log("Failed to get transactions", e);
            }
        },

        async saveCategory(item, newCategory) {
            if (!newCategory || newCategory === item.category) return;
            const previousCategory = item.category;
            try {
                item.category = newCategory;
                await ApiRequests.updateTransactionCategory(item);
            } catch (e) {
                console.log("Failed to update category", e);
                item.category = previousCategory;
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
        },

        async sortedCategories() {
            await this.getCategories();
            this.orderedCategories = Array(Object.keys(this.categories).length).fill(null);
            Object.entries(this.categories).forEach(([category, rank]) => {
                let position = rank - 1
                this.orderedCategories[position] = category;
            });
        },

        async getNewTransactions() {
            try {
                this.loadingTransactions = true;
                this.error = null;
                console.log("Fetching uncategorized transactions...");
                
                const response = await ApiRequests.getNewTransactions();
                console.log("Transaction response:", response.data);
                
                // Check if there's an error message in the response
                if (response.data.error) {
                    console.error("API returned an error:", response.data.error);
                    this.error = `Server error: ${response.data.error}`;
                    this.loadingTransactions = false;
                    return;
                }
                
                // Reset state
                this.uncategorizedTransactions = [];
                this.misformattedTransactions = [];
                this.currentTransactionIndex = 0;
                this.completedAll = false;
                this.newTransactions = false;
                this.redoTransactions = false;
                
                // Update with new data
                this.uncategorizedTransactions = response.data.transactions || [];
                this.misformattedTransactions = response.data.misformatted_transactions || [];
                
                console.log(`Found ${this.uncategorizedTransactions.length} uncategorized transactions`);
                console.log(`Found ${this.misformattedTransactions.length} misformatted transactions`);
                
                // Determine which view to show
                if (this.uncategorizedTransactions.length > 0) {
                    this.newTransactions = true;
                    this.redoTransactions = false;
                } else if (this.misformattedTransactions.length > 0) {
                    this.redoTransactions = true;
                    this.newTransactions = false;
                } else {
                    this.completedAll = true;
                }
                
                this.loadingTransactions = false;
                return response.data;
            } catch (e) {
                this.loadingTransactions = false;
                console.error("Failed to get transactions", e);
                this.error = `Error: ${e.message || "Failed to load transactions"}`;
                this.completedAll = false;
                return null;
            }
        },

        async updateCategory(category) {
            if (!this.currentTransaction) return;

            try {
                this.currentTransaction.category = category
                await ApiRequests.updateTransactionCategory(this.currentTransaction);
                
                this.currentTransactionIndex++;
                
                if (this.currentTransactionIndex >= this.uncategorizedTransactions.length) {
                    if (this.misformattedTransactions.length > 0) {
                        this.currentTransactionIndex = 0;
                        this.newTransactions = false;
                        this.redoTransactions = true;  
                    } else {
                        this.newTransactions = false;
                        this.completedAll = true; 
                    }
                    this.loadRuleSuggestionCount();
                }
            } catch (e) {
                console.log("Failed to update category", e);
                this.showNotification("Failed to save category. Please try again.", "error");
            }
        },

        async addTransaction() {
            let dateValue = "";
            let floatValue = 0;
            if (!this.misformattedDate || !this.misformattedAmount || !this.misformattedCat || !this.misformattedVendor) {
                this.errorText = "Please fill out all fields."
                return;
            }

            dateValue = this.convertToDateFormat(this.misformattedDate)
            floatValue = parseFloat(this.misformattedAmount);
            if (dateValue == "" && !floatValue) {
                this.errorText = "Please enter the date in the format DD-MM-YYYY and enter a number for the amount."
                return;
            } else if (dateValue == "") {
                this.errorText = "Please enter the date in the format DD-MM-YYYY."
                return;
            } else if (!floatValue) {
                this.errorText = "Please enter a number for the amount."
                return;
            }

            try {
                var data = {
                    "reference_data": this.misformattedTransactions[this.currentTransactionIndex],
                    "date": dateValue,
                    "amount": floatValue,
                    "category": this.misformattedCat,
                    "vendor": this.misformattedVendor,
                    "index": this.currentTransactionIndex
                }
                const response = await ApiRequests.addTransaction(data);
                this.misformattedTransactions = response.data;
                this.currentTransactionIndex = 0;
                this.errorText = null;

                // Clear the input fields for the next misformatted transaction
                this.misformattedDate = null;
                this.misformattedAmount = null;
                this.misformattedCat = null;
                this.misformattedVendor = null;

                this.showNotification("Transaction added");

                // No misformatted transactions left -> show completion screen
                if (this.misformattedTransactions.length === 0) {
                    this.redoTransactions = false;
                    this.newTransactions = false;
                    this.completedAll = true;
                }
            } catch (e) {
                console.log("Failed to add transaction", e);
                this.showNotification("Failed to add transaction. Please try again.", "error");
            }
        },

        resetTransactions() {
            this.newTransactions = false;
            this.currentTransactionIndex = 0;
        },

        formatDate(dateString) {
            if (!dateString) return '';
            
            const date = new Date(dateString);
            if (isNaN(date.getTime())) return dateString;
            
            const options = { 
                year: 'numeric', 
                month: 'long', 
                day: 'numeric' 
            };
            
            return date.toLocaleDateString('en-US', options);
        },


        formatCardIssuer(cardIssuer, fallback) {
            // Display the specific card; fall back to the family when the issuer
            // is missing (e.g. a generic/unrecognized upload).
            let value = cardIssuer || fallback || '';
            if (!value) return '';

            if (value.includes('capone')) {
                value = value.replace('capone', 'Capital One');
            }
            const withSpaces = value.replace(/_/g, ' ');

            return withSpaces
                .split(' ')
                .map(word => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase())
                .join(' ');
        },

        convertToDateFormat(dateString) {
            const date = new Date(dateString);          
            if (isNaN(date.getTime())) {
                return "";
            }
            
            const day = String(date.getDate()).padStart(2, '0');
            const month = String(date.getMonth() + 1).padStart(2, '0'); 
            const year = date.getFullYear();

            return `${day}-${month}-${year}`;
        },

        showNotification(text, color = 'success') {
            this.snackbar.text = text;
            this.snackbar.color = color;
            this.snackbar.show = true;
        },

        async loadCardPresets() {
            try {
                const response = await ApiRequests.getSettings();
                const v = response.data?.values || {};
                if (Array.isArray(v['cards.owned']) && v['cards.owned'].length) {
                    this.cardOptions = v['cards.owned'];
                }
            } catch (e) {
                console.error("Failed to load card presets:", e);
            }
        },

        openPresetDialog(keys, title) {
            this.presetDialogKeys = keys;
            this.presetDialogTitle = title;
            this.presetDialog = true;
        },

        onPresetsSaved(updated) {
            if (Array.isArray(updated['cards.owned'])) {
                this.cardOptions = updated['cards.owned'];
            }
        },

        onFileSelected(e) {
            const files = e.target.files;
            if (files && files.length) {
                this.selectedFile = files[0];
            }
        },

        onDrop(e) {
            this.dragActive = false;
            const files = e.dataTransfer?.files;
            if (files && files.length) {
                this.selectedFile = files[0];
            }
        },

        async onSaveUpload() {
            if (!this.selectedFile) return;

            this.uploading = true;
            try {
                const cardType = this.selectedCard ? CARD_LABEL_TO_TYPE[this.selectedCard] : null;
                const response = await ApiRequests.uploadTransactions(this.selectedFile, cardType);
                const data = response.data || {};

                if (data.status === 'parsed') {
                    const cardLabel = data.card_type || 'unknown card';
                    this.showNotification(
                        `Detected ${cardLabel}. Added ${data.added} transaction(s)` +
                        (data.misformatted ? `, ${data.misformatted} need review.` : '.')
                    );
                    // Surface the newly added transactions for categorization.
                    this.tab = 'new';
                    this.getNewTransactions();
                } else if (data.status === 'processing') {
                    this.showNotification(
                        'File uploaded and is being processed. Check Categorize New shortly.',
                        'info'
                    );
                }

                // Reset the form.
                this.selectedFile = null;
                this.selectedCard = null;
                if (this.$refs.fileInput) this.$refs.fileInput.value = '';
            } catch (e) {
                console.error("Failed to upload transactions", e);
                const detail = e.response?.data?.detail || e.message || 'Upload failed.';
                this.showNotification(`Upload failed: ${detail}`, 'error');
            } finally {
                this.uploading = false;
            }
        }
    }
}
</script>

<style scoped>
.tool-buttons {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    padding: 4px 0 0;
}

@media (max-width: 599px) {
    .cat-row {
        margin: 0 -4px;
    }
    .cat-col {
        padding: 4px !important;
    }
    .cat-btn-phone {
        font-size: 0.8125rem;
        padding: 0 6px !important;
    }
    .tool-buttons {
        display: grid;
        grid-template-columns: 1fr 1fr;
        padding: 4px 0 0;
    }
    .tool-buttons .suggest-note {
        grid-column: 1 / -1;
    }
}

.transaction-card-mobile {
    padding: 8px 0;
}

.upload-dropzone {
    border: 2px dashed #bdbdbd;
    border-radius: 12px;
    padding: 32px 16px;
    text-align: center;
    cursor: pointer;
    transition: border-color 0.2s, background-color 0.2s;
}

.upload-dropzone--active {
    border-color: #1976d2;
    background-color: rgba(25, 118, 210, 0.06);
}
</style>