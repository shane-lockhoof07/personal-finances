<!-- SummaryStats.vue -->
<!--
  A few headline figures side by side, on one row at every width. Labels,
  values and details each get their own grid row, so the values stay level
  when a label wraps on a phone.
-->
<template>
  <div class="summary-stats">
    <template v-for="stat in stats" :key="stat.label">
      <div class="stat-label">{{ stat.label }}</div>
      <div class="stat-value">{{ stat.value }}</div>
      <div class="stat-detail">{{ stat.detail }}</div>
    </template>
  </div>
</template>

<script>
export default {
  name: 'SummaryStats',
  props: {
    // [{ label, value, detail? }]
    stats: {
      type: Array,
      required: true
    }
  }
}
</script>

<style scoped>
.summary-stats {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, 1fr);
  grid-template-rows: repeat(3, auto);
  column-gap: 16px;
  text-align: center;
}

.stat-label {
  font-size: 1rem;
  line-height: 1.75;
}

.stat-value {
  font-size: 1.5rem;
  line-height: 1.35;
}

.stat-detail {
  font-size: 0.875rem;
  font-weight: 500;
}

/* Phones: small enough that "September" fits a quarter of the card. */
@media (max-width: 599.98px) {
  .summary-stats {
    column-gap: 4px;
  }

  .stat-label {
    font-size: 0.75rem;
    line-height: 1.3;
    margin-bottom: 2px;
  }

  .stat-value {
    font-size: clamp(0.8125rem, 4vw, 1rem);
  }

  .stat-detail {
    font-size: 0.75rem;
  }
}
</style>
