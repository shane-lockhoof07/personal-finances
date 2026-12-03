<template>
  <div class="chart-container" :style="{ height }">
    <div ref="chart" class="chart"></div>
  </div>
</template>

<script>
import * as echarts from "echarts";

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
    window.addEventListener("resize", this.resizeChart);
  },
  beforeUnmount() {
    window.removeEventListener("resize", this.resizeChart);
    if (this.chart) {
      this.chart.dispose();
    }
  },
  methods: {
    initChart() {
      this.chart = echarts.init(this.$refs.chart);
      this.updateChart();
    },
    resizeChart() {
      if (this.chart) {
        this.chart.resize();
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
              <div>Spent: $${params.value.toLocaleString()}</div>
              <div>Budget: $${params.data.budget.toLocaleString()}</div>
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
            radius: ["28%", "52%"], // Balanced size for labels
            center: ["50%", "50%"], // Centered since title is now inside
            data: pieData,
            avoidLabelOverlap: true,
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
              distanceToLabelLine: 10,
              formatter: (params) => {
                const spent = params.value.toLocaleString();
                const budget = params.data.budget.toLocaleString();
                return `{name|${params.name}}\n{spent|Spent: $${spent}}\n{budget|Budget: $${budget}}`;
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
              length: 20,
              length2: 40,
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
            top: "center",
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
