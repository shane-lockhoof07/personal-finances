<template>
  <div>
    <v-tabs v-model="tab" bg-color="#ccccccff" height="56">
      <v-tab value="account">Account</v-tab>
      <v-tab value="presets">Presets</v-tab>
      <v-tab v-if="isAdmin" value="backup">Backup &amp; Restore</v-tab>
      <v-tab v-if="isAdmin" value="users">Users</v-tab>
      <v-tab v-if="isAdmin" value="ai">AI</v-tab>
      <v-tab v-if="isAdmin" value="linked">Linked accounts</v-tab>
      <v-tab v-if="isAdmin" value="update">Updates</v-tab>
    </v-tabs>

    <!-- Save All bar — presets tab only -->
    <div v-if="tab === 'presets'" class="d-flex align-center px-4 py-3">
      <div class="text-subtitle-1">
        Manage the preset values used throughout the app.
      </div>
      <v-spacer></v-spacer>
      <v-btn
        color="primary"
        :loading="savingAll"
        :disabled="loading || !hasAnyEdits"
        @click="saveAll"
      >
        <v-icon start>mdi-content-save-all</v-icon>
        Save All
      </v-btn>
    </div>

    <v-window v-model="tab" :touch="false">
      <v-window-item value="presets">
        <v-container fluid>
          <div v-if="loading" class="d-flex justify-center py-8">
            <v-progress-circular indeterminate color="primary"></v-progress-circular>
          </div>

          <v-expansion-panels v-else multiple v-model="openPanels">
            <v-expansion-panel
              v-for="card in registry"
              :key="card.page"
            >
              <v-expansion-panel-title>
                <span class="text-h6">{{ card.page }}</span>
                <v-chip
                  v-if="cardEditCount(card) > 0"
                  size="small"
                  color="primary"
                  class="ml-3"
                >
                  {{ cardEditCount(card) }} edited
                </v-chip>
              </v-expansion-panel-title>

              <v-expansion-panel-text>
                <div
                  v-for="group in card.groups"
                  :key="group.component"
                  class="mb-4"
                >
                  <div class="text-subtitle-2 text-medium-emphasis mb-2">
                    {{ group.component }}
                  </div>

                  <v-row
                    v-for="preset in group.presets"
                    :key="preset.key"
                    align="center"
                    class="preset-row"
                    no-gutters
                  >
                    <v-col cols="12" md="5" class="pr-md-4 py-2">
                      <div class="font-weight-medium">{{ preset.label }}</div>
                      <div class="text-caption text-medium-emphasis">
                        {{ preset.desc }}
                      </div>
                    </v-col>
                    <v-col cols="12" md="7" class="py-2">
                      <v-combobox
                        v-if="preset.type === 'stringList'"
                        :model-value="listValue(preset.key)"
                        @update:model-value="(val) => setListValue(preset.key, val)"
                        variant="outlined"
                        density="compact"
                        hide-details="auto"
                        chips
                        closable-chips
                        multiple
                        clearable
                        :placeholder="placeholderFor(preset)"
                        :messages="isEdited(preset.key) ? `Original: ${displayValue(defaults[preset.key])}` : ''"
                      ></v-combobox>
                      <ColorListField
                        v-else-if="preset.type === 'colorList'"
                        :model-value="listValue(preset.key)"
                        @update:model-value="(val) => setListValue(preset.key, val)"
                        :messages="isEdited(preset.key) ? `Original: ${displayValue(defaults[preset.key])}` : ''"
                      ></ColorListField>
                      <v-text-field
                        v-else
                        v-model="working[preset.key]"
                        variant="outlined"
                        density="compact"
                        hide-details="auto"
                        :prefix="preset.type === 'currency' ? '$' : ''"
                        :suffix="preset.type === 'percent' ? '%' : ''"
                        :placeholder="placeholderFor(preset)"
                        :messages="isEdited(preset.key) ? `Original: ${displayValue(defaults[preset.key])}` : ''"
                      ></v-text-field>
                    </v-col>
                  </v-row>
                </div>

                <div class="d-flex justify-end mt-2">
                  <v-btn
                    color="primary"
                    variant="tonal"
                    :loading="savingCard === card.page"
                    :disabled="cardEditCount(card) === 0"
                    @click="saveCard(card)"
                  >
                    <v-icon start>mdi-content-save</v-icon>
                    Save
                  </v-btn>
                </div>
              </v-expansion-panel-text>
            </v-expansion-panel>

            <!-- Investments: a date-effective history, not a scalar preset, so
                 it's managed through its own dialog rather than the registry. -->
            <v-expansion-panel>
              <v-expansion-panel-title>
                <span class="text-h6">Investments</span>
              </v-expansion-panel-title>
              <v-expansion-panel-text>
                <div class="mb-4">
                  <div class="text-subtitle-2 text-medium-emphasis mb-2">
                    Past Months Financial Overview
                  </div>
                  <v-row align="center" class="preset-row" no-gutters>
                    <v-col cols="12" md="8" class="pr-md-4 py-2">
                      <div class="font-weight-medium">Monthly Investment Amount</div>
                      <div class="text-caption text-medium-emphasis">
                        The monthly investment contribution subtracted in the
                        financial overview. Each entry applies from its effective
                        month until the next change, so you can adjust the amount
                        going forward or correct past months.
                      </div>
                    </v-col>
                    <v-col cols="12" md="4" class="py-2 d-flex justify-md-end">
                      <v-btn
                        color="primary"
                        variant="tonal"
                        prepend-icon="mdi-chart-line-variant"
                        @click="investmentDialog = true"
                      >
                        Edit Investment Amounts
                      </v-btn>
                    </v-col>
                  </v-row>
                </div>
              </v-expansion-panel-text>
            </v-expansion-panel>
          </v-expansion-panels>
        </v-container>
      </v-window-item>

      <v-window-item value="account">
        <v-container fluid>
          <v-row>
            <!-- Change username / password -->
            <v-col cols="12" md="6">
              <v-card variant="outlined">
                <v-card-title class="text-h6">
                  <v-icon start>mdi-account-cog</v-icon>
                  Account
                </v-card-title>
                <v-card-subtitle>
                  Signed in as <strong>{{ currentUsername }}</strong> ({{ role }})
                </v-card-subtitle>
                <v-card-text>
                  <v-text-field
                    v-model="account.displayName"
                    label="Display name"
                    variant="outlined"
                    density="compact"
                    :placeholder="displayName"
                    hint="Leave blank to keep it"
                    persistent-hint
                    class="mb-3"
                  ></v-text-field>
                  <v-text-field
                    v-model="account.newPassword"
                    label="New password"
                    type="password"
                    variant="outlined"
                    density="compact"
                    autocomplete="new-password"
                    hint="At least 10 characters. Leave blank to keep your current password. Your other sessions are signed out."
                    persistent-hint
                    class="mb-3"
                  ></v-text-field>
                  <v-text-field
                    v-model="account.confirmPassword"
                    label="Confirm new password"
                    type="password"
                    variant="outlined"
                    density="compact"
                    autocomplete="new-password"
                    class="mb-3"
                  ></v-text-field>
                  <v-divider class="mb-3"></v-divider>
                  <v-text-field
                    v-model="account.currentPassword"
                    label="Current password (required to save)"
                    type="password"
                    variant="outlined"
                    density="compact"
                    autocomplete="current-password"
                    prepend-inner-icon="mdi-lock"
                  ></v-text-field>
                </v-card-text>
                <v-card-actions>
                  <v-spacer></v-spacer>
                  <v-btn
                    color="primary"
                    variant="flat"
                    :loading="savingAccount"
                    @click="saveAccount"
                  >
                    <v-icon start>mdi-content-save</v-icon>
                    Save changes
                  </v-btn>
                </v-card-actions>
              </v-card>
            </v-col>
            <v-col v-if="canEdit" cols="12" md="6">
              <NotificationSettings />
            </v-col>
            <v-col v-if="aiUsage && aiUsage.enabled" cols="12" md="6">
              <v-card variant="outlined">
                <v-card-title class="text-h6">
                  <v-icon start>mdi-robot-outline</v-icon>
                  AI suggestions this month
                </v-card-title>
                <v-card-text>
                  ${{ aiUsage.spent_usd.toFixed(2) }} of your ${{ aiUsage.limit_usd.toFixed(2) }} monthly limit.
                  <v-progress-linear
                    class="mt-3"
                    :model-value="aiUsage.limit_usd ? (100 * aiUsage.spent_usd) / aiUsage.limit_usd : 0"
                    color="primary"
                    height="8"
                    rounded
                  ></v-progress-linear>
                </v-card-text>
              </v-card>
            </v-col>
          </v-row>
        </v-container>
      </v-window-item>

      <v-window-item v-if="isAdmin" value="users">
        <UserAdmin />
      </v-window-item>

      <v-window-item v-if="isAdmin" value="ai">
        <AiSettings />
      </v-window-item>

      <v-window-item v-if="isAdmin" value="linked">
        <LinkedAccounts />
      </v-window-item>

      <v-window-item v-if="isAdmin" value="update">
        <v-container fluid>
          <UpdatePanel />
        </v-container>
      </v-window-item>

      <v-window-item v-if="isAdmin" value="backup">
        <v-container fluid>
          <!-- Manual backup / export -->
          <v-card class="mb-4" variant="outlined">
            <v-card-title>Manual Backup</v-card-title>
            <v-card-text>
              <div class="text-body-2 text-medium-emphasis mb-4">
                A backup is a complete pg dump of the database — every
                transaction, budget, setting and balance. Export one to your
                computer, or save one on the server to restore from later.
              </div>
              <div class="d-flex flex-wrap" style="gap: 12px">
                <v-btn
                  color="primary"
                  :loading="exporting"
                  @click="exportNow"
                >
                  <v-icon start>mdi-download</v-icon>
                  Export &amp; download now
                </v-btn>
                <v-btn
                  color="primary"
                  variant="tonal"
                  :loading="creating"
                  @click="createServerBackup"
                >
                  <v-icon start>mdi-content-save</v-icon>
                  Create server backup
                </v-btn>
              </div>
            </v-card-text>
          </v-card>

          <!-- Server-side backups list -->
          <v-card class="mb-4" variant="outlined">
            <v-card-title class="d-flex align-center">
              Server Backups
              <v-spacer></v-spacer>
              <v-btn
                size="small"
                variant="text"
                :loading="loadingBackups"
                @click="loadBackups"
              >
                <v-icon start>mdi-refresh</v-icon>
                Refresh
              </v-btn>
            </v-card-title>
            <v-card-text>
              <div v-if="loadingBackups" class="d-flex justify-center py-6">
                <v-progress-circular indeterminate color="primary"></v-progress-circular>
              </div>
              <div
                v-else-if="backups.length === 0"
                class="text-medium-emphasis text-body-2 py-4"
              >
                No backups on the server yet.
              </div>
              <v-table v-else density="compact">
                <thead>
                  <tr>
                    <th class="text-left">Filename</th>
                    <th class="text-left">Created</th>
                    <th class="text-left">Size</th>
                    <th class="text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="b in backups" :key="b.filename">
                    <td>
                      {{ b.filename }}
                      <v-chip v-if="b.is_auto" size="x-small" class="ml-2">auto</v-chip>
                    </td>
                    <td>{{ formatDate(b.created_at) }}</td>
                    <td>{{ formatSize(b.size_bytes) }}</td>
                    <td class="text-right">
                      <v-btn
                        icon="mdi-download"
                        size="small"
                        variant="text"
                        :loading="downloadingName === b.filename"
                        @click="downloadServerBackup(b.filename)"
                      ></v-btn>
                      <v-btn
                        icon="mdi-delete"
                        size="small"
                        variant="text"
                        color="error"
                        :loading="deletingName === b.filename"
                        @click="confirmDelete(b.filename)"
                      ></v-btn>
                    </td>
                  </tr>
                </tbody>
              </v-table>
            </v-card-text>
          </v-card>

          <!-- Restore -->
          <v-card class="mb-4" variant="outlined">
            <v-card-title>Restore</v-card-title>
            <v-card-text>
              <v-alert type="warning" variant="tonal" density="compact" class="mb-4">
                Restoring <strong>overwrites the entire database</strong> with the
                contents of the uploaded backup. A safety backup of the current
                data is taken automatically before the restore runs.
              </v-alert>
              <v-file-input
                v-model="restoreFile"
                label="Backup file (.dump)"
                accept=".dump"
                variant="outlined"
                density="compact"
                prepend-icon="mdi-database-import"
                show-size
                clearable
              ></v-file-input>
              <div class="d-flex justify-end">
                <v-btn
                  color="error"
                  :disabled="!restoreFile"
                  @click="openRestoreDialog"
                >
                  <v-icon start>mdi-database-import</v-icon>
                  Restore
                </v-btn>
              </div>
            </v-card-text>
          </v-card>

          <!-- Scheduled backups -->
          <v-card class="mb-4" variant="outlined">
            <v-card-title>Scheduled Backups</v-card-title>
            <v-card-text>
              <div v-if="loadingSchedule" class="d-flex justify-center py-6">
                <v-progress-circular indeterminate color="primary"></v-progress-circular>
              </div>
              <template v-else>
                <v-switch
                  v-model="schedule.enabled"
                  label="Enable automatic backups"
                  color="primary"
                  hide-details
                  class="mb-2"
                ></v-switch>
                <v-row>
                  <v-col cols="6" md="4">
                    <v-select
                      v-model="schedule.frequency"
                      :items="frequencyOptions"
                      label="Frequency"
                      variant="outlined"
                      density="compact"
                      hide-details
                      :disabled="!schedule.enabled"
                    ></v-select>
                  </v-col>
                  <v-col cols="6" md="4">
                    <v-select
                      v-model="schedule.hour"
                      :items="hourOptions"
                      label="Time of day"
                      variant="outlined"
                      density="compact"
                      hide-details
                      :disabled="!schedule.enabled"
                    ></v-select>
                  </v-col>
                  <v-col v-if="schedule.frequency === 'weekly'" cols="6" md="4">
                    <v-select
                      v-model="schedule.dayOfWeek"
                      :items="dayOptions"
                      label="Day of week"
                      variant="outlined"
                      density="compact"
                      hide-details
                      :disabled="!schedule.enabled"
                    ></v-select>
                  </v-col>
                  <v-col cols="6" md="4">
                    <v-text-field
                      v-model.number="schedule.retention"
                      type="number"
                      min="1"
                      label="Keep last N backups"
                      variant="outlined"
                      density="compact"
                      hide-details
                      :disabled="!schedule.enabled"
                    ></v-text-field>
                  </v-col>
                </v-row>
                <div class="d-flex justify-end mt-4">
                  <v-btn
                    color="primary"
                    :loading="savingSchedule"
                    @click="saveSchedule"
                  >
                    <v-icon start>mdi-content-save</v-icon>
                    Save schedule
                  </v-btn>
                </div>
              </template>
            </v-card-text>
          </v-card>
        </v-container>
      </v-window-item>
    </v-window>

    <!-- Restore confirmation dialog -->
    <v-dialog v-model="restoreDialog" max-width="520" persistent>
      <v-card>
        <v-card-title>Confirm Restore</v-card-title>
        <v-card-text>
          <p class="mb-3">
            This will overwrite the entire database with
            <strong>{{ restoreFile && restoreFile.name }}</strong>. A safety
            backup of the current data will be created first.
          </p>
          <p class="mb-2">
            Type <strong>RESTORE</strong> and your current password to confirm.
            Everyone is signed out afterwards.
          </p>
          <v-text-field
            v-model="confirmPhrase"
            placeholder="RESTORE"
            variant="outlined"
            density="compact"
            hide-details
            autofocus
            class="mb-3"
          ></v-text-field>
          <v-text-field
            v-model="restorePassword"
            label="Current password"
            type="password"
            autocomplete="current-password"
            variant="outlined"
            density="compact"
            hide-details
          ></v-text-field>
        </v-card-text>
        <v-card-actions>
          <v-spacer></v-spacer>
          <v-btn variant="text" :disabled="restoring" @click="closeRestoreDialog">
            Cancel
          </v-btn>
          <v-btn
            color="error"
            :loading="restoring"
            :disabled="confirmPhrase !== 'RESTORE' || !restorePassword"
            @click="doRestore"
          >
            Restore
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Delete confirmation dialog -->
    <v-dialog v-model="deleteDialog" max-width="440">
      <v-card>
        <v-card-title>Delete Backup</v-card-title>
        <v-card-text>
          Delete <strong>{{ pendingDelete }}</strong>? This cannot be undone.
        </v-card-text>
        <v-card-actions>
          <v-spacer></v-spacer>
          <v-btn variant="text" @click="deleteDialog = false">Cancel</v-btn>
          <v-btn color="error" @click="doDelete">Delete</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <InvestmentHistoryDialog v-model="investmentDialog" />

    <v-snackbar v-model="snackbar.show" :color="snackbar.color" :timeout="3000">
      {{ snackbar.text }}
    </v-snackbar>
  </div>
</template>

<script>
import ApiRequests from "@/api/requests";
import ColorListField from "@/components/ColorListField.vue";
import { useAuth } from "@/composables/useAuth";
import {
  PRESET_REGISTRY,
  typeForKey,
  toDisplay,
  fromDisplay,
} from "@/composables/presetsRegistry";
import InvestmentHistoryDialog from "@/components/InvestmentHistoryDialog.vue";
import UserAdmin from "@/components/UserAdmin.vue";
import AiSettings from "@/components/AiSettings.vue";
import LinkedAccounts from "@/components/LinkedAccounts.vue";
import UpdatePanel from "@/components/UpdatePanel.vue";
import NotificationSettings from "@/components/NotificationSettings.vue";

export default {
  name: "Settings",
  components: {
    InvestmentHistoryDialog,
    ColorListField,
    UserAdmin,
    AiSettings,
    LinkedAccounts,
    UpdatePanel,
    NotificationSettings,
  },
  setup() {
    const { username, displayName, role, isAdmin, canEdit, logout, loadMe } = useAuth();
    return { authUsername: username, displayName, role, isAdmin, canEdit, logout, loadMe };
  },
  data() {
    return {
      tab: "account",
      registry: PRESET_REGISTRY,
      openPanels: [0, 1, 2, 3],
      loading: true,
      savingAll: false,
      savingCard: null,
      investmentDialog: false,
      // Map of key -> default value (from backend)
      defaults: {},
      // Map of key -> persisted value as a display string
      original: {},
      // Map of key -> current editable display string (bound to the fields)
      working: {},
      snackbar: { show: false, text: "", color: "success" },
      // Account tab state
      account: {
        displayName: "",
        newPassword: "",
        confirmPassword: "",
        currentPassword: "",
      },
      savingAccount: false,
      aiUsage: null,

      // --- Backup & Restore tab state ---
      backups: [],
      loadingBackups: false,
      backupsLoaded: false,
      exporting: false,
      creating: false,
      downloadingName: null,
      deletingName: null,
      // Restore
      restoreFile: null,
      restoreDialog: false,
      confirmPhrase: "",
      restorePassword: "",
      restoring: false,
      // Delete confirmation
      deleteDialog: false,
      pendingDelete: null,
      // Schedule
      loadingSchedule: false,
      savingSchedule: false,
      schedule: {
        enabled: true,
        frequency: "daily",
        hour: 3,
        dayOfWeek: 0,
        retention: 14,
      },
      frequencyOptions: [
        { title: "Daily", value: "daily" },
        { title: "Weekly", value: "weekly" },
      ],
      dayOptions: [
        { title: "Monday", value: 0 },
        { title: "Tuesday", value: 1 },
        { title: "Wednesday", value: 2 },
        { title: "Thursday", value: 3 },
        { title: "Friday", value: 4 },
        { title: "Saturday", value: 5 },
        { title: "Sunday", value: 6 },
      ],
      hourOptions: Array.from({ length: 24 }, (_, h) => ({
        title: `${String(h).padStart(2, "0")}:00`,
        value: h,
      })),
    };
  },
  computed: {
    hasAnyEdits() {
      return Object.keys(this.working).some((key) => this.isEdited(key));
    },
    currentUsername() {
      return this.authUsername || "—";
    },
  },
  watch: {
    tab(value) {
      // Lazy-load the backup tab's data the first time it's opened.
      if (value === "backup" && !this.backupsLoaded) {
        this.loadBackups();
        this.loadSchedule();
      }
    },
  },
  async created() {
    await this.loadSettings();
    try {
      this.aiUsage = (await ApiRequests.getMyAiUsage()).data;
    } catch {
      this.aiUsage = null;
    }
  },
  methods: {
    // Pretty display for the "Original: ..." hint.
    displayValue(value) {
      if (Array.isArray(value)) return value.join(", ");
      return String(value);
    },

    placeholderFor(preset) {
      return toDisplay(this.defaults[preset.key]);
    },

    isEdited(key) {
      return this.working[key] !== this.original[key];
    },

    // stringList presets are stored in `working` as a comma-joined display
    // string but edited as an array of chips. These convert between the two.
    listValue(key) {
      const str = this.working[key];
      if (!str) return [];
      return String(str)
        .split(",")
        .map((s) => s.trim())
        .filter((s) => s.length > 0);
    },

    setListValue(key, arr) {
      const cleaned = (arr || []).map((s) => String(s).trim()).filter((s) => s.length > 0);
      this.working[key] = cleaned.join(", ");
    },

    cardEditCount(card) {
      let count = 0;
      for (const group of card.groups) {
        for (const preset of group.presets) {
          if (this.isEdited(preset.key)) count += 1;
        }
      }
      return count;
    },

    async loadSettings() {
      this.loading = true;
      try {
        const response = await ApiRequests.getSettings();
        const { values = {}, defaults = {} } = response.data || {};
        this.defaults = defaults;

        const original = {};
        const working = {};
        for (const card of this.registry) {
          for (const group of card.groups) {
            for (const preset of group.presets) {
              const raw = values[preset.key];
              const display = toDisplay(raw);
              original[preset.key] = display;
              working[preset.key] = display;
            }
          }
        }
        this.original = original;
        this.working = working;
      } catch (error) {
        this.showNotification("Failed to load settings", "error");
        console.error("Failed to load settings:", error);
      } finally {
        this.loading = false;
      }
    },

    // Build the { key: parsedValue } payload for a set of keys, edited only.
    buildPayload(keys) {
      const payload = {};
      for (const key of keys) {
        if (this.isEdited(key)) {
          payload[key] = fromDisplay(this.working[key], typeForKey(key));
        }
      }
      return payload;
    },

    async persist(payload) {
      const response = await ApiRequests.updateSettings(payload);
      const { values = {} } = response.data || {};
      // Refresh original (and normalize working) from the saved values so the
      // edited hint clears for everything that was just saved.
      for (const key of Object.keys(payload)) {
        const display = toDisplay(values[key]);
        this.original[key] = display;
        this.working[key] = display;
      }
    },

    async saveCard(card) {
      const keys = card.groups.flatMap((g) => g.presets.map((p) => p.key));
      const payload = this.buildPayload(keys);
      if (Object.keys(payload).length === 0) return;

      this.savingCard = card.page;
      try {
        await this.persist(payload);
        this.showNotification(`${card.page} presets saved`, "success");
      } catch (error) {
        this.showNotification(`Failed to save ${card.page} presets`, "error");
        console.error("Failed to save settings:", error);
      } finally {
        this.savingCard = null;
      }
    },

    async saveAll() {
      const allKeys = this.registry.flatMap((c) =>
        c.groups.flatMap((g) => g.presets.map((p) => p.key))
      );
      const payload = this.buildPayload(allKeys);
      if (Object.keys(payload).length === 0) return;

      this.savingAll = true;
      try {
        await this.persist(payload);
        this.showNotification("All presets saved", "success");
      } catch (error) {
        this.showNotification("Failed to save presets", "error");
        console.error("Failed to save settings:", error);
      } finally {
        this.savingAll = false;
      }
    },

    // --- Account ---
    async saveAccount() {
      if (!this.account.currentPassword) {
        this.showNotification("Enter your current password to save changes", "error");
        return;
      }
      const wantsName = !!this.account.displayName.trim();
      const wantsPassword = !!this.account.newPassword;
      if (!wantsName && !wantsPassword) {
        this.showNotification("Nothing to change", "error");
        return;
      }
      if (wantsPassword && this.account.newPassword !== this.account.confirmPassword) {
        this.showNotification("New passwords do not match", "error");
        return;
      }
      const payload = { current_password: this.account.currentPassword };
      if (wantsName) payload.display_name = this.account.displayName.trim();
      if (wantsPassword) payload.new_password = this.account.newPassword;

      this.savingAccount = true;
      try {
        await ApiRequests.updateAccount(payload);
        await this.loadMe();
        this.account = { displayName: "", newPassword: "", confirmPassword: "", currentPassword: "" };
        this.showNotification("Account updated", "success");
      } catch (error) {
        const detail = error?.response?.data?.detail || "Failed to update account";
        this.showNotification(typeof detail === "string" ? detail : "Failed to update account", "error");
      } finally {
        this.savingAccount = false;
      }
    },

    // ----- Backup & Restore -----
    formatSize(bytes) {
      if (bytes == null) return "";
      const units = ["B", "KB", "MB", "GB"];
      let n = bytes;
      let i = 0;
      while (n >= 1024 && i < units.length - 1) {
        n /= 1024;
        i += 1;
      }
      return `${n.toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
    },

    formatDate(iso) {
      if (!iso) return "";
      const d = new Date(iso);
      return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
    },

    // Trigger a browser download from a blob response.
    triggerBlobDownload(blob, filename) {
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);
    },

    async loadBackups() {
      this.loadingBackups = true;
      try {
        const response = await ApiRequests.listBackups();
        this.backups = (response.data && response.data.backups) || [];
        this.backupsLoaded = true;
      } catch (error) {
        this.showNotification("Failed to load backups", "error");
        console.error("Failed to load backups:", error);
      } finally {
        this.loadingBackups = false;
      }
    },

    async exportNow() {
      this.exporting = true;
      try {
        const response = await ApiRequests.exportBackup();
        const disposition = response.headers["content-disposition"] || "";
        const match = disposition.match(/filename="?([^"]+)"?/);
        const filename = match ? match[1] : "finances_backup.dump";
        this.triggerBlobDownload(response.data, filename);
        this.showNotification("Backup exported", "success");
        // The export is also retained server-side; refresh the list if loaded.
        if (this.backupsLoaded) this.loadBackups();
      } catch (error) {
        this.showNotification("Export failed", "error");
        console.error("Export failed:", error);
      } finally {
        this.exporting = false;
      }
    },

    async createServerBackup() {
      this.creating = true;
      try {
        await ApiRequests.createBackup();
        this.showNotification("Server backup created", "success");
        await this.loadBackups();
      } catch (error) {
        this.showNotification("Backup failed", "error");
        console.error("Backup failed:", error);
      } finally {
        this.creating = false;
      }
    },

    async downloadServerBackup(filename) {
      this.downloadingName = filename;
      try {
        const response = await ApiRequests.downloadBackup(filename);
        this.triggerBlobDownload(response.data, filename);
      } catch (error) {
        this.showNotification("Download failed", "error");
        console.error("Download failed:", error);
      } finally {
        this.downloadingName = null;
      }
    },

    confirmDelete(filename) {
      this.pendingDelete = filename;
      this.deleteDialog = true;
    },

    async doDelete() {
      const filename = this.pendingDelete;
      this.deleteDialog = false;
      this.deletingName = filename;
      try {
        await ApiRequests.deleteBackup(filename);
        this.showNotification("Backup deleted", "success");
        await this.loadBackups();
      } catch (error) {
        this.showNotification("Delete failed", "error");
        console.error("Delete failed:", error);
      } finally {
        this.deletingName = null;
        this.pendingDelete = null;
      }
    },

    openRestoreDialog() {
      this.confirmPhrase = "";
      this.restoreDialog = true;
    },

    closeRestoreDialog() {
      this.restoreDialog = false;
      this.confirmPhrase = "";
      this.restorePassword = "";
    },

    async doRestore() {
      // v-file-input can yield a File or an array depending on config.
      const file = Array.isArray(this.restoreFile)
        ? this.restoreFile[0]
        : this.restoreFile;
      if (!file) return;

      this.restoring = true;
      try {
        const response = await ApiRequests.restoreBackup(file, this.restorePassword);
        const data = response.data || {};
        const msg = data.message || "Database restored";
        this.showNotification(msg, "success");
        this.restoreDialog = false;
        this.confirmPhrase = "";
        this.restorePassword = "";
        this.restoreFile = null;

        // The restore replaced the sessions table: sign in again.
        if (data.reauth_required) {
          setTimeout(() => {
            this.logout({ local: true });
            window.location.assign(`${import.meta.env.BASE_URL}login`.replace(/\/{2,}/g, "/"));
          }, 2500);
          return;
        }
        if (this.backupsLoaded) this.loadBackups();
      } catch (error) {
        const detail =
          (error.response &&
            error.response.data &&
            error.response.data.detail) ||
          "Restore failed";
        this.showNotification(detail, "error");
        console.error("Restore failed:", error);
      } finally {
        this.restoring = false;
      }
    },

    async loadSchedule() {
      this.loadingSchedule = true;
      try {
        const response = await ApiRequests.getSettings();
        const values = (response.data && response.data.values) || {};
        this.schedule = {
          enabled: values["backup.enabled"] ?? true,
          frequency: values["backup.frequency"] ?? "daily",
          hour: values["backup.hour"] ?? 3,
          dayOfWeek: values["backup.dayOfWeek"] ?? 0,
          retention: values["backup.retention"] ?? 14,
        };
      } catch (error) {
        this.showNotification("Failed to load backup schedule", "error");
        console.error("Failed to load backup schedule:", error);
      } finally {
        this.loadingSchedule = false;
      }
    },

    async saveSchedule() {
      this.savingSchedule = true;
      try {
        await ApiRequests.updateSettings({
          "backup.enabled": this.schedule.enabled,
          "backup.frequency": this.schedule.frequency,
          "backup.hour": Number(this.schedule.hour),
          "backup.dayOfWeek": Number(this.schedule.dayOfWeek),
          "backup.retention": Number(this.schedule.retention),
        });
        this.showNotification("Backup schedule saved", "success");
      } catch (error) {
        this.showNotification("Failed to save backup schedule", "error");
        console.error("Failed to save backup schedule:", error);
      } finally {
        this.savingSchedule = false;
      }
    },

    showNotification(text, color = "success") {
      this.snackbar = { show: true, text, color };
    },
  },
};
</script>

<style scoped>
.preset-row {
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}
.preset-row:last-of-type {
  border-bottom: none;
}
</style>
