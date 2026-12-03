<template>
  <v-container fluid>
    <v-alert v-if="settings && !settings.keys_storable" type="warning" variant="tonal" class="mb-4">
      FIN_MASTER_KEYS is not set on the API, so provider keys cannot be stored.
    </v-alert>

    <v-row v-if="settings">
      <v-col cols="12" md="6">
        <v-card variant="outlined">
          <v-card-title class="text-h6">
            <v-icon start>mdi-server-network</v-icon>
            Providers
          </v-card-title>
          <v-card-subtitle>Keys are stored encrypted and never shown again.</v-card-subtitle>
          <v-card-text>
            <v-table density="compact" class="mb-4">
              <tbody>
                <tr v-for="p in settings.providers" :key="p.id">
                  <td>
                    {{ p.name }}
                    <div class="text-caption text-medium-emphasis">
                      {{ p.kind }}<span v-if="p.base_url"> · {{ p.base_url }}</span>
                      <span v-if="p.has_key"> · key …{{ p.key_last4 || "set" }}</span>
                    </div>
                  </td>
                  <td class="text-right text-no-wrap">
                    <v-btn size="small" variant="text" @click="test(p)">Test</v-btn>
                    <v-btn icon="mdi-delete" size="small" variant="text" color="error" @click="remove(p)"></v-btn>
                  </td>
                </tr>
                <tr v-if="!settings.providers.length">
                  <td class="text-medium-emphasis">None yet. Suggestions use history only.</td>
                </tr>
              </tbody>
            </v-table>
            <v-divider class="mb-4"></v-divider>
            <div class="text-subtitle-2 mb-2">Add a provider</div>
            <v-text-field v-model="draft.name" label="Name" variant="outlined" density="compact" class="mb-2"></v-text-field>
            <v-select v-model="draft.kind" :items="kindOptions" label="Kind" variant="outlined" density="compact"
              class="mb-2"></v-select>
            <v-text-field v-if="draft.kind === 'openai_compatible'" v-model="draft.base_url"
              label="Base URL (e.g. http://ollama.lan:11434/v1)" variant="outlined" density="compact" class="mb-2"
              hint="http and private addresses need the host in OUTBOUND_ALLOW_HOSTS" persistent-hint></v-text-field>
            <v-text-field v-model="draft.api_key" label="API key" type="password" autocomplete="off" variant="outlined"
              density="compact"></v-text-field>
            <div class="d-flex justify-end">
              <v-btn color="primary" variant="flat" :loading="saving" @click="addProvider">Add</v-btn>
            </div>
          </v-card-text>
        </v-card>
      </v-col>

      <v-col cols="12" md="6">
        <v-card variant="outlined">
          <v-card-title class="text-h6">
            <v-icon start>mdi-tag-text-outline</v-icon>
            Category suggestions
          </v-card-title>
          <v-card-subtitle>{{ route.description }}</v-card-subtitle>
          <v-card-text>
            <v-switch v-model="route.enabled" label="Use a model for vendors history does not know" color="primary"
              hide-details class="mb-2"></v-switch>
            <v-select v-model="route.policy" :items="policyOptions" label="When" variant="outlined" density="compact"
              class="mb-2"></v-select>
            <div class="text-subtitle-2 mb-1">Fast (when statements arrive)</div>
            <v-row dense>
              <v-col cols="12" sm="4"><v-select v-model="route.fast_provider_id" :items="providerOptions" label="Provider"
                  variant="outlined" density="compact" clearable></v-select></v-col>
              <v-col cols="12" sm="5"><v-text-field v-model="route.fast_model" label="Model" variant="outlined"
                  density="compact"></v-text-field></v-col>
              <v-col cols="12" sm="3"><v-select v-model="route.fast_effort" :items="settings.efforts" label="Effort"
                  variant="outlined" density="compact" clearable></v-select></v-col>
            </v-row>
            <div class="text-subtitle-2 mb-1">Strong (overnight re-check)</div>
            <v-row dense>
              <v-col cols="12" sm="4"><v-select v-model="route.strong_provider_id" :items="providerOptions"
                  label="Provider" variant="outlined" density="compact" clearable></v-select></v-col>
              <v-col cols="12" sm="5"><v-text-field v-model="route.strong_model" label="Model" variant="outlined"
                  density="compact"></v-text-field></v-col>
              <v-col cols="12" sm="3"><v-select v-model="route.strong_effort" :items="settings.efforts" label="Effort"
                  variant="outlined" density="compact" clearable></v-select></v-col>
            </v-row>
            <v-row dense>
              <v-col cols="12" sm="4"><v-text-field v-model="route.refine_window" label="Overnight window"
                  variant="outlined" density="compact" hint="Local time, e.g. 01:00-05:00" persistent-hint></v-text-field></v-col>
              <v-col cols="12" sm="4"><v-text-field v-model.number="route.default_user_monthly_usd" type="number"
                  label="Per person, $/month" variant="outlined" density="compact"></v-text-field></v-col>
              <v-col cols="12" sm="4"><v-text-field v-model.number="route.overnight_monthly_usd" type="number"
                  label="Overnight, $/month" variant="outlined" density="compact"></v-text-field></v-col>
            </v-row>
            <div class="text-caption text-medium-emphasis">
              Overnight spend this month: ${{ settings.overnight_spent_usd.toFixed(2) }}. Prices as of
              {{ settings.prices_as_of }}; local models cost nothing.
            </div>
          </v-card-text>
          <v-card-actions>
            <v-btn variant="text" :loading="refining" @click="refineNow">Run overnight pass now</v-btn>
            <v-spacer></v-spacer>
            <v-btn color="primary" variant="flat" :loading="saving" @click="saveRoute">Save</v-btn>
          </v-card-actions>
        </v-card>

        <v-card variant="outlined" class="mt-4">
          <v-card-title class="text-h6">
            <v-icon start>mdi-cash-multiple</v-icon>
            Spend this month
          </v-card-title>
          <v-card-text>
            <v-table density="compact">
              <tbody>
                <tr v-for="u in settings.users" :key="u.id">
                  <td>{{ u.display_name }}</td>
                  <td>${{ u.spent_usd.toFixed(2) }}</td>
                  <td style="max-width: 140px">
                    <v-text-field :model-value="u.monthly_usd" type="number" density="compact" variant="plain"
                      hide-details :placeholder="`default $${route.default_user_monthly_usd}`"
                      @change="(e) => setLimit(u, e.target.value)"></v-text-field>
                  </td>
                </tr>
              </tbody>
            </v-table>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>

    <v-snackbar v-model="snack.show" :color="snack.color" :timeout="3500">{{ snack.text }}</v-snackbar>
  </v-container>
</template>

<script>
import ApiRequests from "@/api/requests";

const detail = (e, fallback) => {
  const d = e?.response?.data?.detail;
  return typeof d === "string" ? d : fallback;
};

export default {
  name: "AiSettings",
  data() {
    return {
      settings: null,
      route: {},
      saving: false,
      refining: false,
      draft: { name: "Anthropic", kind: "anthropic", base_url: "", api_key: "" },
      snack: { show: false, text: "", color: "success" },
      kindOptions: [
        { title: "Anthropic", value: "anthropic" },
        { title: "OpenAI-compatible (Ollama, vLLM, …)", value: "openai_compatible" },
      ],
      policyOptions: [
        { title: "Fast now, strong overnight", value: "fast_then_refine" },
        { title: "Fast only", value: "fast_only" },
        { title: "Strong only, right away", value: "strong_only" },
      ],
    };
  },
  computed: {
    providerOptions() {
      return (this.settings?.providers || []).map((p) => ({ title: p.name, value: p.id }));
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
        this.settings = (await ApiRequests.getAiSettings()).data;
        this.route = { ...this.settings.routes.categorize };
      } catch (e) {
        this.notify(detail(e, "Failed to load AI settings"), "error");
      }
    },
    async addProvider() {
      this.saving = true;
      try {
        const body = { ...this.draft };
        if (!body.base_url) delete body.base_url;
        if (!body.api_key) delete body.api_key;
        const { data } = await ApiRequests.createAiProvider(body);
        this.notify(`Added ${data.name}`);
        this.draft = { name: "", kind: "anthropic", base_url: "", api_key: "" };
        await this.load();
        if (!this.route.fast_provider_id) this.route.fast_provider_id = data.id;
        if (!this.route.strong_provider_id) this.route.strong_provider_id = data.id;
      } catch (e) {
        this.notify(detail(e, "Could not add the provider"), "error");
      } finally {
        this.saving = false;
      }
    },
    async test(p) {
      const model = p.id === this.route.strong_provider_id ? this.route.strong_model : this.route.fast_model;
      try {
        const { data } = await ApiRequests.testAiProvider(p.id, model || "claude-haiku-5-5");
        this.notify(data.ok ? `${p.name}: works` : `${p.name}: ${data.error}`, data.ok ? "success" : "error");
      } catch (e) {
        this.notify(detail(e, "Test failed"), "error");
      }
    },
    async remove(p) {
      if (!window.confirm(`Remove ${p.name}? Its key is deleted.`)) return;
      try {
        await ApiRequests.deleteAiProvider(p.id);
        await this.load();
      } catch (e) {
        this.notify(detail(e, "Could not remove"), "error");
      }
    },
    async saveRoute() {
      this.saving = true;
      try {
        const { description, ...body } = this.route;
        await ApiRequests.saveAiRoute("categorize", body);
        this.notify("Saved");
        await this.load();
      } catch (e) {
        this.notify(detail(e, "Could not save"), "error");
      } finally {
        this.saving = false;
      }
    },
    async setLimit(u, value) {
      const v = value === "" ? null : Number(value);
      try {
        await ApiRequests.setAiLimit(u.id, v);
        this.notify("Limit saved");
        await this.load();
      } catch (e) {
        this.notify(detail(e, "Could not save the limit"), "error");
      }
    },
    async refineNow() {
      this.refining = true;
      try {
        const { data } = await ApiRequests.refineNow();
        this.notify(data.error ? `Overnight pass: ${data.error}` : `Overnight pass: ${data.model} suggestion(s)`,
          data.error ? "error" : "success");
      } catch (e) {
        this.notify(detail(e, "Failed"), "error");
      } finally {
        this.refining = false;
      }
    },
  },
};
</script>
