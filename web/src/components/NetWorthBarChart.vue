<template>
  <div class="chart-container" :style="{ height }">
    <div ref="chart" v-chart-motion class="chart"></div>
  </div>
</template>

<script>
import * as echarts from '@/plugins/echarts';
import { compactMoney, fullMoney, shortMoney } from '@/composables/chartFormat';

export default {
  name: 'NetWorthBarChart',
  props: {
    netWorthData: {
      type: Array,
      required: true,
      // Expected format: [{ month: 'Jan', year: '2025', savings: 1000, investments: 5000 }, ...]
    },
    height: {
      type: String,
      default: '400px'
    },
    title: {
      type: String,
      default: 'Net Worth History'
    }
  },
  data() {
    return {
      chart: null,
      narrow: false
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
    // A phone-width chart gets smaller axis text and a tighter grid.
    isNarrow() {
      return this.$refs.chart.clientWidth < 560;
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
      if (!this.chart || !this.netWorthData || this.netWorthData.length === 0) return;

      // Prepare data
      const months = this.netWorthData.map(item => `${item.month} ${item.year}`);
      const savings = this.netWorthData.map(item => item.savings);
      const investments = this.netWorthData.map(item => item.investments);
      const totals = this.netWorthData.map(item => item.savings + item.investments);

      // In-bar values run vertically, so they fit a phone's narrow bars; a
      // segment shorter than its own label shows none. Both are measured as
      // the chart draws, so the labels follow the axis scale and resizes.
      const labelFontSize = this.narrow ? 10 : 11;
      const labelFits = (value, text) => {
        const height = Math.abs(
          this.chart.convertToPixel({ yAxisIndex: 0 }, 0) -
          this.chart.convertToPixel({ yAxisIndex: 0 }, value)
        );
        const { width } = echarts.format.getTextRect(text, `bold ${labelFontSize}px sans-serif`);
        return height >= width + 4;
      };
      const segmentLabel = {
        show: true,
        position: 'inside',
        rotate: 90,
        formatter: (params) => {
          const value = typeof params.value === 'object' ? params.value.value : params.value;
          if (!value) return '';
          const text = shortMoney(value);
          return labelFits(value, text) ? text : '';
        },
        color: '#1e1e1e',
        fontSize: labelFontSize,
        fontWeight: 'bold'
      };

      const option = {
        title: {
          text: this.title,
          left: 'center',
          top: 10,
          textStyle: {
            color: '#FFFFFF',
            fontSize: 18,
            fontWeight: 'bold'
          }
        },
        tooltip: {
          trigger: 'axis',
          axisPointer: {
            type: 'shadow'
          },
          formatter: (params) => {
            let tooltip = `<div style="font-weight: bold; margin-bottom: 5px;">${params[0].name}</div>`;

            let totalValue = 0;
            params.forEach(param => {
              const value = typeof param.value === 'object' ? param.value.value : param.value;
              const colorSpan = `<span style="display:inline-block;margin-right:5px;border-radius:50%;width:10px;height:10px;background-color:${param.color};"></span>`;
              tooltip += `<div style="padding: 3px 0">${colorSpan}${param.seriesName}: ${fullMoney(value)}</div>`;
              totalValue += value;
            });

            tooltip += `<div style="font-weight: bold; margin-top: 5px; padding-top: 5px; border-top: 1px solid #666;">Total: ${fullMoney(totalValue)}</div>`;

            return tooltip;
          },
          backgroundColor: 'rgba(50,50,50,0.9)',
          borderColor: '#333',
          textStyle: {
            color: '#fff'
          }
        },
        legend: {
          data: ['Investments', 'Savings'],
          bottom: 0,
          itemWidth: this.narrow ? 20 : 25,
          itemHeight: this.narrow ? 12 : 14,
          textStyle: {
            color: '#FFFFFF'
          }
        },
        grid: {
          left: this.narrow ? 4 : 36, // wide charts also fit the axis title
          right: this.narrow ? 8 : 24,
          bottom: 32,
          top: 56,
          containLabel: true
        },
        xAxis: {
          type: 'category',
          data: months,
          axisLabel: {
            color: '#FFFFFF',
            rotate: 45,
            fontSize: this.narrow ? 10 : 11
          },
          axisLine: {
            lineStyle: {
              color: '#FFFFFF'
            }
          }
        },
        yAxis: {
          type: 'value',
          name: this.narrow ? '' : 'Net Worth',
          nameLocation: 'middle',
          nameGap: 50,
          nameTextStyle: {
            color: '#FFFFFF',
            fontSize: 14
          },
          axisLabel: {
            color: '#FFFFFF',
            fontSize: this.narrow ? 10 : 12,
            formatter: compactMoney
          },
          axisLine: {
            lineStyle: {
              color: '#FFFFFF'
            }
          },
          splitLine: {
            lineStyle: {
              color: '#444'
            }
          }
        },
        series: [
          {
            name: 'Investments',
            type: 'bar',
            stack: 'total',
            data: investments,
            itemStyle: {
              color: '#74b9ff' // Blue
            },
            emphasis: {
              focus: 'series'
            },
            label: segmentLabel
          },
          {
            name: 'Savings',
            type: 'bar',
            stack: 'total',
            data: savings.map((value, index) => ({
              value: value,
              total: totals[index]
            })),
            itemStyle: {
              color: '#55efc4' // Green/Teal
            },
            emphasis: {
              focus: 'series'
            },
            label: segmentLabel
          }
        ]
      };

      this.chart.setOption(option);
    },
    // Method to export chart as image (for email use)
    exportAsImage(type = 'png') {
      if (!this.chart) return null;
      return this.chart.getDataURL({
        type: type,
        pixelRatio: 2,
        backgroundColor: '#1e1e1e'
      });
    }
  },
  watch: {
    netWorthData: {
      handler() {
        this.updateChart();
      },
      deep: true
    }
  }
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
