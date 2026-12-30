<!-- NetWorthForecastChart.vue -->
<!--
  Rolling 12 months of net worth plus a 3-month linear forecast.

  History and forecast share a single stacked series per field so the stack
  totals stay continuous across the boundary; the forecast bars are
  distinguished by thin black diagonal stripes rather than by colour, so the
  savings/investments colours match the chart above. Historical bars stay
  solid.
-->
<template>
  <div :style="{ height: height }" class="chart-container">
    <v-chart
      v-chart-motion
      ref="chart"
      class="chart"
      :option="chartOption"
      autoresize
    />
  </div>
</template>

<script>
import "@/plugins/echarts";
import VChart from "vue-echarts";
import { useBreakpoints } from "@/composables/useBreakpoints";
import { compactMoney, responsiveLegend } from "@/composables/chartFormat";

export default {
  name: "NetWorthForecastChart",
  components: { VChart },
  setup() {
    const { isMobile } = useBreakpoints();
    return { isMobile };
  },
  props: {
    // [{ year, month, savings, investments }] oldest -> newest
    history: {
      type: Array,
      default: () => [],
    },
    // Same shape, with forecast: true
    forecast: {
      type: Array,
      default: () => [],
    },
    stackedFields: {
      type: Array,
      default: () => ["savings", "investments"],
    },
    stackedNames: {
      type: Array,
      default: () => ["Savings", "Investments"],
    },
    stackedColors: {
      type: Array,
      default: () => ["#74b9ff", "#55efc4"],
    },
    height: {
      type: String,
      default: "400px",
    },
    legendTextColor: {
      type: String,
      default: "#FFFFFF",
    },
  },
  computed: {
    points() {
      return [...this.history, ...this.forecast];
    },

    categories() {
      // Abbreviated month + 2-digit year: the window spans a year boundary, so
      // bare month names would repeat ambiguously.
      return this.points.map(
        (p) => `${String(p.month).slice(0, 3)} '${String(p.year).slice(-2)}`,
      );
    },

    chartOption() {
      const firstForecastIndex = this.history.length;

      const series = this.stackedFields.map((field, index) => {
        const color = this.stackedColors[index] || undefined;

        return {
          name: this.stackedNames[index] || field,
          type: "bar",
          stack: "total",
          emphasis: { focus: "series" },
          data: this.points.map((p, i) => {
            const value = Number(p[field]) || 0;
            const isForecast = i >= firstForecastIndex;
            if (!isForecast) return value;

            // Same fill colour, overlaid with a diagonal dashed decal and a
            // dashed border so forecast bars read as provisional.
            return {
              value,
              itemStyle: {
                color,
                borderColor: color,
                borderWidth: 1,
                borderType: "dashed",
                decal: {
                  symbol: "rect",
                  color: "#000000",
                  // Thin stripes: 2px of ink to 9px of gap, so the bar keeps
                  // reading as its series colour with the pattern on top.
                  dashArrayX: [1, 0],
                  dashArrayY: [2, 9],
                  rotation: -Math.PI / 4,
                  symbolSize: 1,
                },
              },
            };
          }),
          itemStyle: { color },
        };
      });

      return {
        // Decals are applied per data item on the forecast bars only. The
        // aria decal feature is left off deliberately: enabling it makes
        // ECharts assign its default decal palette to EVERY series, which
        // patterns the historical bars too.
        aria: { enabled: false },
        tooltip: {
          trigger: "axis",
          axisPointer: { type: "shadow" },
          textStyle: { fontSize: this.isMobile ? 12 : 14 },
          formatter: (params) => {
            if (!params.length) return "";
            const idx = params[0].dataIndex;
            const isForecast = idx >= firstForecastIndex;

            let result = `${params[0].name}`;
            result += isForecast
              ? ' <em style="opacity:0.75">(forecast)</em><br/>'
              : "<br/>";

            let total = 0;
            params.forEach((param) => {
              const value = Number(param.value) || 0;
              total += value;
              result += `${param.seriesName}: ${this.formatCurrency(value)}<br/>`;
            });
            result += `<strong>Total: ${this.formatCurrency(total)}</strong>`;
            return result;
          },
        },
        legend: responsiveLegend(this.isMobile, {
          data: [...this.stackedNames],
          textStyle: {
            color: this.legendTextColor,
            fontSize: this.isMobile ? 11 : 12,
          },
          itemWidth: this.isMobile ? 20 : 25,
          itemHeight: this.isMobile ? 12 : 14,
        }),
        grid: {
          left: this.isMobile ? 4 : 16,
          right: this.isMobile ? 8 : 24,
          bottom: this.isMobile ? 32 : 40, // room for the legend
          top: this.isMobile ? 12 : 16,
          containLabel: true,
        },
        xAxis: {
          type: "category",
          data: this.categories,
          axisLabel: {
            interval: 0,
            rotate: this.isMobile || this.categories.length > 10 ? 45 : 0,
            fontSize: this.isMobile ? 10 : 12,
          },
        },
        yAxis: {
          type: "value",
          axisLabel: {
            formatter: compactMoney,
            fontSize: this.isMobile ? 10 : 12,
          },
        },
        series,
      };
    },
  },
  methods: {
    formatCurrency(value) {
      return new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
        minimumFractionDigits: 0,
        maximumFractionDigits: 0,
      }).format(value || 0);
    },
  },
};
</script>

<style scoped>
.chart-container {
  width: 100%;
  min-height: 300px;
}

.chart {
  height: 100%;
  width: 100%;
}
</style>
