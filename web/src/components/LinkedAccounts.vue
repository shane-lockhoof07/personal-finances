<template>
  <v-container fluid>
    <template v-if="settings">
      <v-alert v-if="settings.demo" type="info" variant="tonal" class="mb-4">
        Linked accounts are disabled in the demo.
      </v-alert>
      <v-alert v-else-if="!settings.tokens_storable" type="warning" variant="tonal" class="mb-4">
        FIN_MASTER_KEYS is not set on the API, so a SimpleFIN connection cannot be stored.
      </v-alert>

      <v-card variant="outlined" class="mb-4">
        <v-card-title class="text-h6">
          <v-icon start>mdi-bank-transfer-in</v-icon>
          Linked accounts
        </v-card-title>
        <v-card-subtitle>
          Posted card transactions arrive daily at {{ syncTimeText }} ({{ settings.timezone }}) through
          SimpleFIN. Pending ones wait until they post.
        </v-card-subtitle>
        <v-card-text>
          <ol class="ml-5 mb-4 text-body-2">
            <li>
              On the <a href="https://beta-bridge.simplefin.org/" target="_blank" rel="noopener noreferrer">SimpleFIN
                Bridge</a>, sign in to your banks and create a setup token for this app.
            </li>
            <li>Paste it here. It works once; this app keeps the access it grants, encrypted.</li>
            <li>For each card: preview it, choose the card and the first date to import, then turn on Import.</li>
          </ol>
          <v-row dense>
            <v-col cols="12" md="8">
              <v-textarea v-model="draft.setup_token" label="Setup token" rows="2" auto-grow variant="outlined"
                density="compact" autocomplete="off" spellcheck="false"></v-textarea>
            </v-col>
            <v-col cols="12" md="4">
              <v-text-field v-model="draft.label" label="Name (optional)" placeholder="SimpleFIN" variant="outlined"
                density="compact"></v-text-field>
            </v-col>
          </v-row>
        </v-card-text>
        <v-card-actions>
          <v-btn color="primary" variant="flat" :disabled="!canAdd" :loading="adding" @click="addConnection">
            <v-icon start>mdi-link-plus</v-icon>
            Add connection
          </v-btn>
          <v-btn variant="text" :disabled="!settings.connections.length || settings.demo" :loading="syncing"
            @click="syncNow">Sync now</v-btn>
        </v-card-actions>
      </v-card>

      <v-card v-if="!settings.demo" variant="outlined" class="mb-4">
        <v-card-title class="text-h6">
          <v-icon start>mdi-clock-outline</v-icon>
          Schedule
        </v-card-title>
        <v-card-text>
          <v-row dense>
            <v-col cols="12" md="6">
              <v-autocomplete v-model="schedule.timezone" :items="timezoneItems" label="Time zone"
                density="compact" variant="outlined"
                :hint="`Also places scheduled backups and the overnight AI pass. Default: ${settings.defaults.timezone}`"
                persistent-hint></v-autocomplete>
            </v-col>
            <v-col cols="6" md="3">
              <v-text-field v-model="schedule.time" type="time" label="Daily fetch" density="compact"
                variant="outlined" :hint="`Default: ${defaultSyncTime}`" persistent-hint></v-text-field>
            </v-col>
          </v-row>
        </v-card-text>
        <v-card-actions>
          <v-btn color="primary" variant="flat" :loading="savingSchedule"
            :disabled="!scheduleChanged || !schedule.timezone || !schedule.time" @click="saveSchedule(false)">
            Save schedule
          </v-btn>
          <v-btn variant="text" :loading="savingSchedule" @click="saveSchedule(true)">Use defaults</v-btn>
        </v-card-actions>
      </v-card>

      <v-card v-for="c in settings.connections" :key="c.id" variant="outlined" class="mb-4">
        <v-card-title class="d-flex align-center flex-wrap">
          {{ c.label }}
          <v-chip size="small" class="ml-2" :color="statusColor(c.status)">{{ statusText(c.status) }}</v-chip>
          <span class="text-caption text-medium-emphasis ml-3">
            {{ c.requests_left_today }} of {{ settings.daily_request_limit }} requests left today
          </span>
          <v-spacer></v-spacer>
          <v-btn size="small" variant="text" :disabled="settings.demo" @click="refresh(c)">Refresh accounts</v-btn>
          <v-btn icon="mdi-delete" size="small" variant="text" color="error" @click="removeConnection(c)"></v-btn>
        </v-card-title>
        <v-card-subtitle>{{ c.server }}</v-card-subtitle>
        <v-card-text>
          <v-alert v-if="c.status === 'revoked'" type="error" variant="tonal" density="compact" class="mb-3">
            SimpleFIN refused this connection (access revoked or credentials wrong). Create a new setup token, add it,
            and remove this one.
          </v-alert>
          <v-alert v-else-if="c.status === 'payment_required'" type="warning" variant="tonal" density="compact"
            class="mb-3">
            The SimpleFIN subscription needs renewing. Renew it on the Bridge, then press Refresh accounts.
          </v-alert>
          <v-alert v-for="(e, i) in c.last_errors" :key="i" type="warning" variant="tonal" density="compact"
            class="mb-2">
            <strong>{{ orgFor(c, e) }}</strong> {{ e.msg || e.code }}
            <span v-if="(e.code || '').startsWith('con.auth')"> — sign in to this bank again on the SimpleFIN
              Bridge.</span>
          </v-alert>

          <v-table density="compact">
            <thead>
              <tr>
                <th>Account</th>
                <th style="min-width: 170px">Card in this app</th>
                <th style="min-width: 170px">Import from</th>
                <th>Flip sign</th>
                <th>Import</th>
                <th>Last sync</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="a in c.accounts" :key="a.id">
                <td>
                  {{ a.name }}
                  <div class="text-caption text-medium-emphasis">
                    {{ a.org_name }}<span v-if="a.balance !== null"> · balance {{ a.balance.toFixed(2) }}
                      {{ a.currency }}</span>
                  </div>
                </td>
                <td>
                  <v-select v-model="a.card_issuer" :items="cardItems" density="compact" variant="plain"
                    hide-details clearable placeholder="Not imported" @update:model-value="suggestStart(a)"></v-select>
                </td>
                <td>
                  <v-text-field v-model="a.import_from" type="date" density="compact" variant="plain"
                    hide-details></v-text-field>
                  <div v-if="statementsEnd(a)" class="text-caption"
                    :class="overlaps(a) ? 'text-error' : 'text-medium-emphasis'">
                    Statements reach {{ statementsEnd(a) }}<span v-if="overlaps(a)">: start after that</span>
                  </div>
                </td>
                <td>
                  <v-switch v-model="a.invert_amount" density="compact" hide-details color="primary"></v-switch>
                </td>
                <td>
                  <v-switch v-model="a.enabled" density="compact" hide-details color="success"
                    :disabled="!a.card_issuer || !a.import_from || overlaps(a)"></v-switch>
                </td>
                <td class="text-caption">
                  <template v-if="a.last_sync_result">
                    <span v-if="a.last_synced_at">{{ new Date(a.last_synced_at).toLocaleString() }}</span>
                    <div>
                      {{ a.last_sync_result.inserted }} new, {{ a.last_sync_result.pending_skipped }} pending
                      <span v-if="a.last_sync_result.reissued">, {{ a.last_sync_result.reissued }} re-issued
                        id(s) matched</span>
                      <span v-if="!a.last_sync_result.complete"> (incomplete: daily limit)</span>
                    </div>
                    <div v-if="a.last_sync_result.problem" class="text-warning">
                      No complete answer from the bank {{ a.last_synced_at ? "since then" : "yet" }}. The missed days
                      are fetched once it works again.
                    </div>
                    <div v-for="g in a.last_sync_result.gaps || []" :key="g.from" class="text-error">
                      Transactions from {{ g.from }} to {{ g.to }} may be missing: the bank no longer returns them.
                    </div>
                  </template>
                  <span v-else class="text-medium-emphasis">never</span>
                </td>
                <td class="text-right text-no-wrap">
                  <v-btn size="small" variant="text" :disabled="settings.demo || c.status !== 'active'"
                    @click="preview(c, a)">Preview</v-btn>
                  <v-btn size="small" variant="flat" color="primary" @click="saveAccount(c, a)">Save</v-btn>
                </td>
              </tr>
              <tr v-if="!c.accounts.length">
                <td colspan="7" class="text-medium-emphasis">No accounts yet. Refresh accounts to list them.</td>
              </tr>
            </tbody>
          </v-table>
        </v-card-text>
      </v-card>

      <v-alert v-if="cutoverNotes.length" type="info" variant="tonal" class="mb-4">
        <div class="mb-1">Statement uploads skip rows that SimpleFIN brings in:</div>
        <div v-for="n in cutoverNotes" :key="n.family">
          {{ n.cards }}: rows dated {{ n.from }} or later
        </div>
        <div class="text-caption mt-1">
          Statements cannot tell these cards apart, so this covers the whole group. Link every card of a group, or
          keep uploading only older statements for the others.
        </div>
      </v-alert>

      <v-card v-if="settings.connections.length" variant="outlined" class="mb-4">
        <v-card-title class="text-h6">
          <v-icon start>mdi-content-duplicate</v-icon>
          Possible duplicates
        </v-card-title>
        <v-card-subtitle>
          Same card and amount within 3 days, one from a statement and one from SimpleFIN; or two identical
          SimpleFIN rows.
        </v-card-subtitle>
        <v-card-text>
          <v-btn variant="tonal" :loading="dupes.loading" @click="loadDuplicates">Check now</v-btn>
          <v-table v-if="dupes.pairs" density="compact" class="mt-3">
            <tbody>
              <template v-for="p in dupes.pairs" :key="p.a.id + p.b.id">
                <tr v-for="side in ['a', 'b']" :key="side">
                  <td class="text-no-wrap">{{ p[side].date }}</td>
                  <td>{{ p[side].vendor }}</td>
                  <td class="text-right">{{ p[side].amount.toFixed(2) }}</td>
                  <td class="text-caption">{{ p[side].card }} · {{ p[side].source }}<span
                      v-if="p[side].category"> · {{ p[side].category }}</span></td>
                  <td class="text-right text-no-wrap">
                    <v-btn size="small" variant="text" color="error" @click="deleteDuplicate(p[side])">Delete this
                      one</v-btn>
                    <v-btn v-if="side === 'a'" size="small" variant="text" @click="dismiss(p)">Not a duplicate</v-btn>
                  </td>
                </tr>
              </template>
              <tr v-if="!dupes.pairs.length">
                <td class="text-medium-emphasis">No possible duplicates.</td>
              </tr>
            </tbody>
          </v-table>
        </v-card-text>
      </v-card>
    </template>

    <v-dialog v-model="previewDialog.show" max-width="820">
      <v-card>
        <v-card-title>Last 30 days as SimpleFIN reports them</v-card-title>
        <v-card-subtitle>
          This app stores purchases as positive amounts; SimpleFIN reports them as negative, so "Flip sign" is
          normally on for a card.
        </v-card-subtitle>
        <v-card-text>
          <v-progress-linear v-if="previewDialog.loading" indeterminate></v-progress-linear>
          <v-table v-else density="compact">
            <thead>
              <tr>
                <th>Date</th>
                <th>Vendor (stored)</th>
                <th>SimpleFIN description</th>
                <th class="text-right">Reported</th>
                <th class="text-right">Stored as</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(t, i) in previewDialog.rows" :key="i">
                <td class="text-no-wrap">{{ t.date }}</td>
                <td>{{ t.vendor }}</td>
                <td class="text-medium-emphasis">{{ t.description }}</td>
                <td class="text-right">{{ t.amount }}</td>
                <td class="text-right">{{ storedAs(t) }}</td>
                <td class="text-caption">{{ t.posted ? "" : "pending" }}</td>
              </tr>
              <tr v-if="!previewDialog.rows.length">
                <td colspan="6" class="text-medium-emphasis">No transactions in the last 30 days.</td>
              </tr>
            </tbody>
          </v-table>
          <v-switch v-if="previewDialog.account" v-model="previewDialog.account.invert_amount" label="Flip sign"
            color="primary" hide-details class="mt-2"></v-switch>
        </v-card-text>
        <v-card-actions>
          <v-spacer></v-spacer>
          <v-btn variant="text" @click="previewDialog.show = false">Close</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <v-snackbar v-model="snack.show" :color="snack.color" :timeout="4500">{{ snack.text }}</v-snackbar>
  </v-container>
</template>

<script>
import ApiRequests from "@/api/requests";

const detail = (e, fallback) => {
  const d = e?.response?.data?.detail;
  return typeof d === "string" ? d : fallback;
};

// "citi_custom" -> "Citi Custom", like card names elsewhere in the app.
const cardName = (key) => String(key || "")
  .replace(/_/g, " ")
  .split(" ")
  .filter(Boolean)
  .map((w) => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase())
  .join(" ");

const hhmm = (h, m) => `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;

export default {
  name: "LinkedAccounts",
  data() {
    return {
      settings: null,
      adding: false,
      syncing: false,
      draft: { setup_token: "", label: "" },
      previewDialog: { show: false, loading: false, rows: [], account: null },
      dupes: { loading: false, pairs: null },
      schedule: { timezone: "", time: "" },
      savingSchedule: false,
      snack: { show: false, text: "", color: "success" },
    };
  },
  computed: {
    syncTimeText() {
      return hhmm(this.settings.sync_hour, this.settings.sync_minute);
    },
    defaultSyncTime() {
      const d = this.settings.defaults;
      return hhmm(d.sync_hour, d.sync_minute);
    },
    timezoneItems() {
      const zones = typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone") : [];
      const all = new Set(zones);
      ["UTC", this.settings?.timezone, this.settings?.defaults?.timezone].forEach((z) => z && all.add(z));
      return [...all].sort();
    },
    scheduleChanged() {
      const s = this.settings;
      return !!s && (this.schedule.timezone !== s.timezone || this.schedule.time !== this.syncTimeText);
    },
    cutoverNotes() {
      const s = this.settings;
      if (!s) return [];
      return Object.entries(s.linked_cutovers || {}).map(([family, from]) => ({
        family,
        from,
        cards: Object.keys(s.card_families).filter((c) => s.card_families[c] === family)
          .map(cardName).join(", ") || cardName(family),
      }));
    },
    // The app's card keys (citi_custom) shown as names (Citi Custom).
    cardItems() {
      return (this.settings?.cards || []).map((c) => ({ title: cardName(c), value: c }));
    },
    canAdd() {
      const s = this.settings;
      return !!(s && !s.demo && s.tokens_storable && this.draft.setup_token.trim().length >= 20);
    },
  },
  created() {
    this.load();
  },
  methods: {
    notify(text, color = "success") {
      this.snack = { show: true, text, color };
    },
    async load() {
      try {
        this.settings = (await ApiRequests.getSimpleFinSettings()).data;
        this.schedule = { timezone: this.settings.timezone, time: this.syncTimeText };
      } catch (e) {
        this.notify(detail(e, "Failed to load linked accounts"), "error");
      }
    },
    async saveSchedule(useDefaults) {
      let body;
      if (useDefaults) {
        body = { "general.timezone": null, "simplefin.syncHour": null, "simplefin.syncMinute": null };
      } else {
        const [h, m] = this.schedule.time.split(":").map(Number);
        body = { "general.timezone": this.schedule.timezone, "simplefin.syncHour": h, "simplefin.syncMinute": m };
      }
      this.savingSchedule = true;
      try {
        await ApiRequests.updateSettings(body);
        await this.load();
        this.notify(`Daily fetch at ${this.syncTimeText} (${this.settings.timezone})`);
      } catch (e) {
        this.notify(detail(e, "Failed to save the schedule"), "error");
      } finally {
        this.savingSchedule = false;
      }
    },
    statusColor(status) {
      return { active: "success", payment_required: "warning" }[status] || "error";
    },
    statusText(status) {
      return { active: "active", payment_required: "payment required", revoked: "refused" }[status] || status;
    },
    orgFor(c, e) {
      if (!e.conn_id) return "";
      const a = c.accounts.find((x) => x.conn_id === e.conn_id);
      return a?.org_name ? `${a.org_name}:` : "";
    },
    statementsEnd(a) {
      const s = this.settings;
      if (!a.card_issuer || !s) return null;
      return s.latest_statement_dates[s.card_families[a.card_issuer]] || null;
    },
    overlaps(a) {
      const end = this.statementsEnd(a);
      return !!(end && a.import_from && a.import_from <= end);
    },
    suggestStart(a) {
      // A family that already imports from SimpleFIN has one shared date.
      const s = this.settings;
      const shared = a.card_issuer && s.linked_cutovers[s.card_families[a.card_issuer]];
      if (shared) {
        a.import_from = shared;
        return;
      }
      const end = this.statementsEnd(a);
      if (!end || (a.import_from && a.import_from > end)) return;
      const d = new Date(`${end}T00:00:00Z`);
      d.setUTCDate(d.getUTCDate() + 1);
      a.import_from = d.toISOString().slice(0, 10);
    },
    async loadDuplicates() {
      this.dupes.loading = true;
      try {
        this.dupes.pairs = (await ApiRequests.getSimpleFinDuplicates()).data.pairs;
      } catch (e) {
        this.notify(detail(e, "Could not check for duplicates"), "error");
      } finally {
        this.dupes.loading = false;
      }
    },
    async deleteDuplicate(t) {
      const what = `${t.date} ${t.vendor} ${t.amount.toFixed(2)} (${t.source})`;
      if (!window.confirm(`Delete ${what}? The other copy stays.`)) return;
      try {
        await ApiRequests.deleteSimpleFinDuplicate(t.id);
        this.notify("Deleted");
        await this.loadDuplicates();
      } catch (e) {
        this.notify(detail(e, "Could not delete"), "error");
      }
    },
    async dismiss(p) {
      try {
        await ApiRequests.dismissSimpleFinDuplicate(p.a.id, p.b.id);
        await this.loadDuplicates();
      } catch (e) {
        this.notify(detail(e, "Could not dismiss"), "error");
      }
    },
    storedAs(t) {
      const n = Number(t.amount);
      if (Number.isNaN(n)) return "";
      return (this.previewDialog.account?.invert_amount ? -n : n).toFixed(2);
    },
    async addConnection() {
      this.adding = true;
      try {
        const body = { setup_token: this.draft.setup_token.trim() };
        if (this.draft.label.trim()) body.label = this.draft.label.trim();
        const { data } = await ApiRequests.addSimpleFinConnection(body);
        this.draft = { setup_token: "", label: "" };
        if (data.error) this.notify(`Connected, but listing accounts failed: ${data.error}`, "warning");
        else this.notify(`Connected: ${data.accounts} account(s)`);
        await this.load();
      } catch (e) {
        this.notify(detail(e, "Could not add the connection"), "error");
      } finally {
        this.adding = false;
      }
    },
    async refresh(c) {
      try {
        const { data } = await ApiRequests.refreshSimpleFinConnection(c.id);
        this.notify(`${data.accounts} account(s)`);
      } catch (e) {
        this.notify(detail(e, "Could not refresh"), "error");
      }
      await this.load();
    },
    async removeConnection(c) {
      const msg = `Remove ${c.label}? Transactions already imported stay. Also revoke its access on the SimpleFIN `
        + "Bridge, where it stays valid until you do.";
      if (!window.confirm(msg)) return;
      try {
        await ApiRequests.deleteSimpleFinConnection(c.id);
        await this.load();
      } catch (e) {
        this.notify(detail(e, "Could not remove"), "error");
      }
    },
    async preview(c, a) {
      this.previewDialog = { show: true, loading: true, rows: [], account: a };
      try {
        this.previewDialog.rows = (await ApiRequests.previewSimpleFinAccount(c.id, a.id)).data.transactions;
      } catch (e) {
        this.previewDialog.show = false;
        this.notify(detail(e, "Could not load transactions"), "error");
      } finally {
        this.previewDialog.loading = false;
      }
    },
    async saveAccount(c, a, applyToFamily = false) {
      try {
        const { data } = await ApiRequests.saveSimpleFinAccount({
          connection_id: c.id,
          account_id: a.id,
          card_issuer: a.card_issuer || null,
          import_from: a.import_from || null,
          invert_amount: a.invert_amount,
          enabled: a.enabled && !!a.card_issuer && !!a.import_from,
          apply_to_family: applyToFamily,
        });
        const moved = data.family_moved || [];
        this.notify(moved.length ? `Saved; ${moved.map(cardName).join(", ")} now also import from ${a.import_from}` : "Saved");
        await this.load();
      } catch (e) {
        // Cards of one family share a first date: offer to move them all.
        if (e?.response?.status === 409 && !applyToFamily
          && window.confirm(`${detail(e, "")}\n\nMove them all to ${a.import_from}?`)) {
          await this.saveAccount(c, a, true);
          return;
        }
        this.notify(detail(e, "Could not save"), "error");
      }
    },
    async syncNow() {
      this.syncing = true;
      try {
        const { data } = await ApiRequests.syncSimpleFinNow();
        if (data.skipped) this.notify(`Sync skipped: ${data.skipped}`, "warning");
        else if (data.errors.length) {
          this.notify(`${data.inserted} new; errors: ${data.errors.map((x) => x.error).join(", ")}`, "error");
        } else this.notify(`${data.inserted} new transaction(s)`);
        await this.load();
      } catch (e) {
        this.notify(detail(e, "Sync failed"), "error");
      } finally {
        this.syncing = false;
      }
    },
  },
};
</script>
