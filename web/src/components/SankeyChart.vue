<template>
  <div class="chart-container" :style="{ height }">
    <div ref="chart" class="chart"></div>
  </div>
</template>

<script>
import * as echarts from 'echarts';

export default {
  name: 'SankeyChart',
  props: {
    sankeyData: {
      type: Object,
      required: true,
      // Expected format: { nodes: [{name: 'Income'}, ...], links: [{source: 'Income', target: 'Spending', value: 1000}, ...] }
    },
    height: {
      type: String,
      default: '1400px'
    },
    title: {
      type: String,
      default: 'Cash Flow'
    }
  },
  data() {
    return {
      chart: null
    };
  },
  mounted() {
    this.initChart();
    window.addEventListener('resize', this.resizeChart);
  },
  beforeUnmount() {
    window.removeEventListener('resize', this.resizeChart);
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
      if (!this.chart || !this.sankeyData || !this.sankeyData.nodes || !this.sankeyData.links) return;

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
          trigger: 'item',
          triggerOn: 'mousemove',
          formatter: (params) => {
            if (params.dataType === 'edge') {
              return `${params.data.source} → ${params.data.target}<br/>$${params.value.toLocaleString()}`;
            } else {
              return `${params.name}<br/>Total: $${params.value.toLocaleString()}`;
            }
          },
          backgroundColor: 'rgba(50,50,50,0.9)',
          borderColor: '#333',
          textStyle: {
            color: '#fff'
          }
        },
        series: [
          {
            type: 'sankey',
            data: this.sankeyData.nodes,
            links: this.sankeyData.links,
            emphasis: {
              focus: 'adjacency'
            },
            lineStyle: {
              color: 'gradient',
              curveness: 0.6,
              opacity: 0.25
            },
            label: {
              color: '#FFFFFF',
              fontSize: 11,
              fontWeight: 'bold',
              formatter: (params) => {
                return `${params.name}\n$${params.value.toLocaleString()}`;
              }
            },
            itemStyle: {
              borderWidth: 2,
              borderColor: '#1e1e1e'
            },
            layoutIterations: 32,
            nodeGap: 50,
            nodeWidth: 15,
            left: '3%',
            right: '12%',
            top: '10%',
            bottom: '10%',
            nodeAlign: 'justify',
            orient: 'horizontal',
            draggable: false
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
    sankeyData: {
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
