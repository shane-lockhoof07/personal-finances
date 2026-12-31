<template>
  <div class="chart-container" :style="{ height }">
    <div ref="chart" v-chart-motion class="chart"></div>
  </div>
</template>

<script>
import * as echarts from "@/plugins/echarts";
import { fullMoney, shortMoney } from "@/composables/chartFormat";

export default {
  name: "SpendingPieChart",
  props: {
    categoryData: {
      type: Array,
      required: true,
      // Expected format: [{ category: 'groceries', spent: 500, budget: 600 }, ...]
    },
    height: {
      type: String,
      default: "500px",
    },
    title: {
      type: String,
      default: "Spending by Category",
    },
  },
  data() {
    return {
      chart: null,
      narrow: false,
      // Color mapping by category name for consistency across charts
      categoryColorMap: {
        groceries: "#FF6B6B", // Red
        gas: "#4ECDC4", // Teal
        automotive: "#45B7D1", // Blue
        housing: "#FFA07A", // Light Salmon
        pet: "#98D8C8", // Mint
        sports: "#F7DC6F", // Yellow
        shopping: "#BB8FCE", // Purple
        travel: "#85C1E2", // Sky Blue
        amazon: "#F8B739", // Orange
        personal: "#52B788", // Green
        gifts: "#E76F51", // Burnt Orange
        entertainment: "#2A9D8F", // Dark Teal
        restaurants: "#E9C46A", // Gold
        medical: "#F4A261", // Sandy Brown
        education: "#264653", // Dark Blue Gray
        utilities: "#FF8C94", // Light Red
        insurance: "#6BCF7F", // Light Green
        subscriptions: "#95A3E8", // Light Purple
        donations: "#FFB84D", // Light Orange
        miscellaneous: "#7D8597", // Gray
      },
      defaultColors: [
        "#FF6B6B",
        "#4ECDC4",
        "#45B7D1",
        "#FFA07A",
        "#98D8C8",
        "#F7DC6F",
        "#BB8FCE",
        "#85C1E2",
        "#F8B739",
        "#52B788",
        "#E76F51",
        "#2A9D8F",
        "#E9C46A",
        "#F4A261",
        "#264653",
      ],
    };
  },
  mounted() {
    this.initChart();
    // Follow the container, not the window: it also changes size when the
    // nav drawer opens or closes, which fires no window resize.
    this.resizeObserver = new ResizeObserver(() => this.resizeChart());
    this.resizeObserver.observe(this.$refs.chart);
  },
  beforeUnmount() {
    if (this.resizeObserver) this.resizeObserver.disconnect();
    if (this.chart) {
      this.chart.dispose();
    }
  },
  methods: {
    initChart() {
      this.chart = echarts.init(this.$refs.chart);
      this.narrow = this.isNarrow();
      this.updateChart();
    },
    // A narrow chart (a phone, or half of a small window) puts the title above
    // the ring and shortens the labels, which otherwise truncate to "...".
    isNarrow() {
      return this.$refs.chart.clientWidth < 480;
    },
    resizeChart() {
      if (!this.chart) return;
      this.chart.resize();
      const narrow = this.isNarrow();
      if (narrow !== this.narrow) {
        this.narrow = narrow;
        this.updateChart();
      }
    },
    updateChart() {
      if (!this.chart || !this.categoryData || this.categoryData.length === 0)
        return;

      // Sort data by amount spent in descending order
      const sortedData = [...this.categoryData].sort(
        (a, b) => b.spent - a.spent,
      );

      // Prepare data for pie chart with consistent colors
      const pieData = sortedData.map((item, index) => {
        const categoryKey = item.category.toLowerCase();
        const color =
          this.categoryColorMap[categoryKey] ||
          this.defaultColors[index % this.defaultColors.length];

        return {
          name: this.toProperCase(item.category),
          value: item.spent,
          budget: item.budget,
          itemStyle: {
            color: color,
          },
        };
      });

      const option = {
        tooltip: {
          trigger: "item",
          formatter: (params) => {
            return `
              <div style="font-weight: bold; margin-bottom: 5px;">${params.name}</div>
              <div>Spent: ${fullMoney(params.value)}</div>
              <div>Budget: ${fullMoney(params.data.budget)}</div>
              <div>Percentage: ${params.percent}%</div>
            `;
          },
          backgroundColor: "rgba(50,50,50,0.9)",
          borderColor: "#333",
          textStyle: {
            color: "#fff",
          },
        },
        series: [
          {
            type: "pie",
            radius: this.narrow ? ["30%", "50%"] : ["28%", "52%"],
            center: this.narrow ? ["50%", "54%"] : ["50%", "50%"],
            data: pieData,
            avoidLabelOverlap: true,
            // Small slices' labels would stack on each other.
            labelLayout: { hideOverlap: true },
            emphasis: {
              itemStyle: {
                shadowBlur: 10,
                shadowOffsetX: 0,
                shadowColor: "rgba(0, 0, 0, 0.5)",
              },
            },
            label: {
              show: true,
              position: "outside",
              distanceToLabelLine: this.narrow ? 4 : 8,
              // Labels line up at the chart's sides and grow inward, so a
              // long name can no longer run off the card.
              alignTo: "edge",
              edgeDistance: this.narrow ? 4 : 12,
              formatter: (params) => {
                const max = this.narrow ? 12 : 18;
                const name = params.name.length > max ? `${params.name.slice(0, max - 1)}…` : params.name;
                const spent = shortMoney(params.value);
                const budget = shortMoney(params.data.budget);
                if (this.narrow) return `{name|${name}}\n{spent|${spent}}`;
                return `{name|${name}}\n{spent|${spent} of ${budget}}`;
              },
              rich: {
                name: {
                  fontSize: 11,
                  fontWeight: "bold",
                  color: "#FFFFFF",
                  lineHeight: 16,
                },
                spent: {
                  fontSize: 9,
                  color: "#CCCCCC",
                  lineHeight: 14,
                },
                budget: {
                  fontSize: 9,
                  color: "#AAAAAA",
                  lineHeight: 14,
                },
              },
              color: "#FFFFFF",
            },
            labelLine: {
              show: true,
              length: this.narrow ? 10 : 20,
              length2: this.narrow ? 12 : 40,
              smooth: 0.2,
              lineStyle: {
                color: "#FFFFFF",
                width: 1,
              },
            },
            itemStyle: {
              borderColor: "#1e1e1e",
              borderWidth: 2,
            },
          },
        ],
        graphic: [
          {
            type: "text",
            left: "center",
            top: this.narrow ? 4 : "center",
            style: {
              text: this.title,
              textAlign: "center",
              fill: "#FFFFFF",
              fontSize: 14,
              fontWeight: "bold",
            },
          },
        ],
      };

      this.chart.setOption(option);
    },
    toProperCase(str) {
      return str
        .split(" ")
        .map(
          (word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase(),
        )
        .join(" ");
    },
    // Method to export chart as image (for email use)
    exportAsImage(type = "png") {
      if (!this.chart) return null;
      return this.chart.getDataURL({
        type: type,
        pixelRatio: 2,
        backgroundColor: "#1e1e1e",
      });
    },
  },
  watch: {
    categoryData: {
      handler() {
        this.updateChart();
      },
      deep: true,
    },
  },
};
</script>

<style scoped>
.chart-container {
  width: 100%;
  position: relative;
}

.chart {
  width: 100%;
  height: 100%;
}
</style>
