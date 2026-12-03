<template>
  <div class="color-list-field">
    <div v-if="label" class="text-body-2 font-weight-medium mb-1">
      {{ label }}
    </div>

    <div class="d-flex flex-wrap align-center ga-2">
      <!-- One swatch per color; click opens a color-wheel popover. -->
      <v-menu
        v-for="(color, index) in colors"
        :key="index"
        :close-on-content-click="false"
        location="bottom start"
      >
        <template #activator="{ props: menuProps }">
          <button
            type="button"
            class="swatch"
            :style="{ backgroundColor: color }"
            :title="color"
            v-bind="menuProps"
          ></button>
        </template>
        <v-card>
          <v-color-picker
            :model-value="color"
            mode="hex"
            show-swatches
            @update:model-value="(val) => updateColor(index, val)"
          ></v-color-picker>
          <v-card-actions>
            <v-spacer></v-spacer>
            <v-btn
              size="small"
              variant="text"
              color="error"
              prepend-icon="mdi-delete"
              @click="removeColor(index)"
            >
              Remove
            </v-btn>
          </v-card-actions>
        </v-card>
      </v-menu>

      <!-- Add a new color. -->
      <v-menu
        v-model="addMenu"
        :close-on-content-click="false"
        location="bottom start"
      >
        <template #activator="{ props: menuProps }">
          <button
            type="button"
            class="swatch swatch--add"
            title="Add color"
            v-bind="menuProps"
            @click="addColor"
          >
            <v-icon size="small">mdi-plus</v-icon>
          </button>
        </template>
        <v-card>
          <v-color-picker
            :model-value="colors[colors.length - 1] || defaultColor"
            mode="hex"
            show-swatches
            @update:model-value="(val) => updateColor(colors.length - 1, val)"
          ></v-color-picker>
        </v-card>
      </v-menu>
    </div>

    <div v-if="messages" class="text-caption text-medium-emphasis mt-1">
      {{ messages }}
    </div>
  </div>
</template>

<script>
const DEFAULT_COLOR = "#888888";

export default {
  name: "ColorListField",
  props: {
    // Array of hex color strings, e.g. ["#FF6B6B", "#4ECDC4"].
    modelValue: { type: Array, default: () => [] },
    label: { type: String, default: "" },
    // Hint line (e.g. the "Original: ..." / "Saved: ..." diff message).
    messages: { type: String, default: "" },
  },
  emits: ["update:modelValue"],
  data() {
    return {
      defaultColor: DEFAULT_COLOR,
      addMenu: false,
    };
  },
  computed: {
    colors() {
      return Array.isArray(this.modelValue) ? this.modelValue : [];
    },
  },
  methods: {
    // Normalize a picker value (hex string, or {hex} object) to a hex string.
    normalizeHex(val) {
      if (val && typeof val === "object") return val.hex || val.hexa || "";
      return val || "";
    },

    emit(next) {
      this.$emit("update:modelValue", next);
    },

    updateColor(index, val) {
      const hex = this.normalizeHex(val);
      if (!hex) return;
      const next = this.colors.slice();
      next[index] = hex;
      this.emit(next);
    },

    addColor() {
      this.emit([...this.colors, this.defaultColor]);
    },

    removeColor(index) {
      const next = this.colors.slice();
      next.splice(index, 1);
      this.emit(next);
    },
  },
};
</script>

<style scoped>
.swatch {
  width: 32px;
  height: 32px;
  border-radius: 6px;
  border: 1px solid rgba(255, 255, 255, 0.25);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  transition: transform 0.1s ease;
}
.swatch:hover {
  transform: scale(1.08);
}
.swatch--add {
  background-color: transparent;
  border-style: dashed;
}
</style>
