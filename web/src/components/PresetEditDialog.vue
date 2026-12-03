<template>
  <v-dialog v-model="open" :max-width="isMobile ? '100%' : '560'">
    <v-card>
      <v-card-title class="d-flex align-center">
        <v-icon start>mdi-tune-variant</v-icon>
        <span>{{ title }}</span>
        <v-spacer></v-spacer>
        <v-btn icon variant="text" @click="cancel">
          <v-icon>mdi-close</v-icon>
        </v-btn>
      </v-card-title>

      <v-divider></v-divider>

      <v-card-text>
        <div v-if="loading" class="d-flex justify-center py-6">
          <v-progress-circular indeterminate color="primary"></v-progress-circular>
        </div>

        <template v-else>
          <div
            v-for="preset in presets"
            :key="preset.key"
            class="mb-3"
          >
            <v-select
              v-if="preset.type === 'select'"
              v-model="working[preset.key]"
              :items="preset.options"
              item-title="title"
              item-value="value"
              :label="preset.label"
              :hint="preset.desc"
              persistent-hint
              variant="outlined"
              density="compact"
              :messages="isEdited(preset.key) ? `Saved: ${displayValue(saved[preset.key])}` : ''"
            ></v-select>
            <v-combobox
              v-else-if="preset.type === 'stringList'"
              :model-value="listValue(preset.key)"
              @update:model-value="(val) => setListValue(preset.key, val)"
              :label="preset.label"
              :hint="preset.desc"
              persistent-hint
              chips
              closable-chips
              multiple
              clearable
              variant="outlined"
              density="compact"
              :messages="isEdited(preset.key) ? `Saved: ${displayValue(saved[preset.key])}` : ''"
            ></v-combobox>
            <ColorListField
              v-else-if="preset.type === 'colorList'"
              :model-value="listValue(preset.key)"
              @update:model-value="(val) => setListValue(preset.key, val)"
              :label="preset.label"
              :messages="isEdited(preset.key) ? `Saved: ${displayValue(saved[preset.key])}` : ''"
            ></ColorListField>
            <v-text-field
              v-else
              v-model="working[preset.key]"
              :label="preset.label"
              :hint="preset.desc"
              persistent-hint
              variant="outlined"
              density="compact"
              :prefix="preset.type === 'currency' ? '$' : ''"
              :suffix="preset.type === 'percent' ? '%' : ''"
              :placeholder="placeholderFor(preset)"
              :messages="isEdited(preset.key) ? `Saved: ${displayValue(saved[preset.key])}` : ''"
            ></v-text-field>
          </div>
        </template>
      </v-card-text>

      <v-divider></v-divider>

      <v-card-actions>
        <v-spacer></v-spacer>
        <v-btn variant="text" :disabled="saving" @click="cancel">Cancel</v-btn>
        <v-btn
          color="primary"
          variant="flat"
          :loading="saving"
          :disabled="loading || !hasEdits"
          @click="save"
        >
          Save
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
import ColorListField from "@/components/ColorListField.vue";
import { useBreakpoints } from "@/composables/useBreakpoints";
import {
  presetsForKeys,
  typeForKey,
  toDisplay,
  fromDisplay,
} from "@/composables/presetsRegistry";

export default {
  name: "PresetEditDialog",
  components: { ColorListField },
  props: {
    // v-model: whether the dialog is open
    modelValue: { type: Boolean, default: false },
    // Preset keys this dialog should edit (in display order)
    presetKeys: { type: Array, required: true },
    // Dialog heading
    title: { type: String, default: "Edit Default" },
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
      defaults: {},
      // Last-saved values as display strings (the baseline to diff against)
      saved: {},
      // Editable copy bound to the fields
      working: {},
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
    presets() {
      return presetsForKeys(this.presetKeys);
    },
    hasEdits() {
      return this.presetKeys.some((key) => this.isEdited(key));
    },
  },
  watch: {
    // (Re)load fresh values from the backend each time the dialog opens.
    modelValue(isOpen) {
      if (isOpen) this.loadValues();
    },
  },
  methods: {
    displayValue(value) {
      if (Array.isArray(value)) return value.join(", ");
      return value === null || value === undefined ? "" : String(value);
    },

    placeholderFor(preset) {
      return toDisplay(this.defaults[preset.key]);
    },

    isEdited(key) {
      return this.working[key] !== this.saved[key];
    },

    // stringList presets are stored in `working` as a comma-joined display
    // string (so the existing diff/save logic is unchanged) but edited as an
    // array of chips. These convert between the two representations.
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

    async loadValues() {
      this.loading = true;
      try {
        const response = await ApiRequests.getSettings();
        const { values = {}, defaults = {} } = response.data || {};
        this.defaults = defaults;

        const saved = {};
        const working = {};
        for (const key of this.presetKeys) {
          const display = toDisplay(values[key]);
          saved[key] = display;
          working[key] = display;
        }
        this.saved = saved;
        this.working = working;
      } catch (error) {
        this.showNotification("Failed to load values", "error");
        console.error("Failed to load preset values:", error);
      } finally {
        this.loading = false;
      }
    },

    async save() {
      const payload = {};
      for (const key of this.presetKeys) {
        if (this.isEdited(key)) {
          payload[key] = fromDisplay(this.working[key], typeForKey(key));
        }
      }
      if (Object.keys(payload).length === 0) {
        this.open = false;
        return;
      }

      this.saving = true;
      try {
        const response = await ApiRequests.updateSettings(payload);
        const { values = {} } = response.data || {};
        // Build the full updated map (parsed values) for the keys we saved so
        // the parent can apply them to its local state immediately.
        const updated = {};
        for (const key of Object.keys(payload)) {
          updated[key] = values[key] !== undefined ? values[key] : payload[key];
          this.saved[key] = toDisplay(updated[key]);
          this.working[key] = this.saved[key];
        }
        this.$emit("saved", updated);
        this.showNotification("Saved", "success");
        this.open = false;
      } catch (error) {
        this.showNotification("Failed to save", "error");
        console.error("Failed to save presets:", error);
      } finally {
        this.saving = false;
      }
    },

    cancel() {
      this.open = false;
    },

    showNotification(text, color = "success") {
      this.snackbar = { show: true, text, color };
    },
  },
};
</script>
